"""Operações de chamado: abertura com triagem, mudanças com histórico, comentários e serialização."""

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models import Category, Customer, EventType, Priority, Status, Ticket, TicketEvent, User, utcnow
from app.schemas import EventOut, TicketDetail, TicketOut, TicketUpdate, TriageOut
from app.services.triage import LOW_CONFIDENCE, TriageResult, sla_due, triage

# Transições permitidas. Fechado é final: um problema novo vira um chamado novo.
TRANSITIONS: dict[Status, set[Status]] = {
    Status.OPEN: {Status.IN_PROGRESS, Status.WAITING_CUSTOMER, Status.RESOLVED, Status.CLOSED},
    Status.IN_PROGRESS: {Status.WAITING_CUSTOMER, Status.RESOLVED, Status.OPEN},
    Status.WAITING_CUSTOMER: {Status.IN_PROGRESS, Status.RESOLVED, Status.CLOSED},
    Status.RESOLVED: {Status.CLOSED, Status.IN_PROGRESS},
    Status.CLOSED: set(),
}


def _event(ticket: Ticket, kind: EventType, author: User | None, **fields) -> TicketEvent:
    event = TicketEvent(type=kind.value, author_id=author.id if author else None, **fields)
    ticket.events.append(event)
    return event


def create_ticket(
    db: Session, customer: Customer, subject: str, description: str, channel: str, author: User | None
) -> tuple[Ticket, TriageResult]:
    result = triage(subject, description)
    now = utcnow()
    ticket = Ticket(
        customer=customer,
        subject=subject,
        description=description,
        channel=channel,
        category=result.category.value,
        category_confidence=result.confidence,
        category_source="model",
        priority=result.priority.value,
        status=Status.OPEN.value,
        created_at=now,
        updated_at=now,
        sla_due_at=sla_due(now, result.priority),
    )
    _event(ticket, EventType.CREATED, author, message=description, to_value=Status.OPEN.value)
    _event(
        ticket,
        EventType.CLASSIFICATION,
        None,
        is_internal=True,
        to_value=result.category.value,
        message=(
            f"Classificação automática: {result.category.value} ({result.confidence:.0%} de confiança"
            f"{', revisar' if result.needs_review else ''}). Prioridade {result.priority.value}: "
            + "; ".join(result.reasons)
        ),
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket, result


def _mark_first_response(ticket: Ticket) -> None:
    if ticket.first_response_at is None:
        ticket.first_response_at = utcnow()


def update_ticket(db: Session, ticket: Ticket, changes: TicketUpdate, author: User) -> Ticket:
    if changes.status is not None and changes.status.value != ticket.status:
        current = Status(ticket.status)
        if changes.status not in TRANSITIONS[current]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Não é possível mudar de '{current.value}' para '{changes.status.value}'.",
            )
        _event(ticket, EventType.STATUS_CHANGE, author, from_value=current.value, to_value=changes.status.value)
        ticket.status = changes.status.value
        if changes.status != Status.OPEN:
            _mark_first_response(ticket)
        if changes.status in (Status.RESOLVED, Status.CLOSED) and ticket.resolved_at is None:
            ticket.resolved_at = utcnow()
        elif changes.status in (Status.IN_PROGRESS, Status.OPEN):
            ticket.resolved_at = None

    if changes.priority is not None and changes.priority.value != ticket.priority:
        _event(ticket, EventType.PRIORITY_CHANGE, author, from_value=ticket.priority, to_value=changes.priority.value)
        ticket.priority = changes.priority.value
        ticket.sla_due_at = sla_due(ticket.created_at, changes.priority)

    if changes.category is not None and (
        changes.category.value != ticket.category or ticket.category_source != "manual"
    ):
        _event(
            ticket,
            EventType.CLASSIFICATION,
            author,
            is_internal=True,
            from_value=ticket.category,
            to_value=changes.category.value,
            message="Categoria revisada pelo atendente.",
        )
        ticket.category = changes.category.value
        ticket.category_source = "manual"

    if changes.unassign and ticket.assigned_to_id is not None:
        _event(ticket, EventType.ASSIGNMENT, author, from_value=str(ticket.assigned_to_id), to_value=None)
        ticket.assigned_to_id = None
    elif changes.assigned_to_id is not None and changes.assigned_to_id != ticket.assigned_to_id:
        agent = db.get(User, changes.assigned_to_id)
        if agent is None or not agent.is_active:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Atendente inválido.")
        _event(
            ticket,
            EventType.ASSIGNMENT,
            author,
            from_value=str(ticket.assigned_to_id) if ticket.assigned_to_id else None,
            to_value=str(agent.id),
            message=f"Atribuído a {agent.full_name}.",
        )
        ticket.assigned_to_id = agent.id

    ticket.updated_at = utcnow()
    db.commit()
    db.refresh(ticket)
    return ticket


def add_comment(
    db: Session, ticket: Ticket, message: str, is_internal: bool, from_customer: bool, author: User
) -> Ticket:
    if Status(ticket.status) == Status.CLOSED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Chamado fechado não recebe mensagens.")
    if from_customer:
        # Mensagem do cliente registrada pelo atendente (ex.: recebida por telefone). Sem autor = cliente.
        _event(ticket, EventType.COMMENT, None, message=message, is_internal=False)
        if Status(ticket.status) == Status.WAITING_CUSTOMER:
            _event(ticket, EventType.STATUS_CHANGE, None, from_value=ticket.status, to_value=Status.IN_PROGRESS.value)
            ticket.status = Status.IN_PROGRESS.value
    else:
        _event(ticket, EventType.COMMENT, author, message=message, is_internal=is_internal)
        if not is_internal:
            _mark_first_response(ticket)
    ticket.updated_at = utcnow()
    db.commit()
    db.refresh(ticket)
    return ticket


def needs_review(ticket: Ticket) -> bool:
    return (
        ticket.category_source == "model"
        and ticket.category_confidence is not None
        and ticket.category_confidence < LOW_CONFIDENCE
    )


def to_out(ticket: Ticket) -> TicketOut:
    return TicketOut(
        id=ticket.id,
        subject=ticket.subject,
        channel=ticket.channel,
        category=Category(ticket.category),
        category_confidence=ticket.category_confidence,
        category_source=ticket.category_source,
        needs_review=needs_review(ticket),
        priority=Priority(ticket.priority),
        status=Status(ticket.status),
        customer_id=ticket.customer_id,
        customer_name=ticket.customer.name,
        assigned_to_id=ticket.assigned_to_id,
        assigned_to_name=ticket.assigned_to.full_name if ticket.assigned_to else None,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
        first_response_at=ticket.first_response_at,
        resolved_at=ticket.resolved_at,
        sla_due_at=ticket.sla_due_at,
        sla_breached=ticket.sla_breached,
    )


def to_detail(ticket: Ticket) -> TicketDetail:
    events = [
        EventOut(
            id=e.id,
            type=e.type,
            message=e.message,
            from_value=e.from_value,
            to_value=e.to_value,
            is_internal=e.is_internal,
            created_at=e.created_at,
            author_name=e.author.full_name if e.author else None,
        )
        for e in ticket.events
    ]
    return TicketDetail(
        **to_out(ticket).model_dump(), description=ticket.description, customer_email=ticket.customer.email,
        events=events,
    )


def triage_out(result: TriageResult) -> TriageOut:
    return TriageOut(
        category=result.category,
        confidence=result.confidence,
        needs_review=result.needs_review,
        priority=result.priority,
        reasons=result.reasons,
    )
