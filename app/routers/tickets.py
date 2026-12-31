"""Chamados: abertura (com triagem automática), listagem com filtros, atualização, mensagens e assistente."""

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db import get_db
from app.models import Category, Customer, EventType, Priority, Status, Ticket, TicketEvent, User
from app.schemas import (
    AssistantOut,
    CommentIn,
    Page,
    PublicTicketCreated,
    PublicTicketIn,
    TicketCreated,
    TicketDetail,
    TicketIn,
    TicketOut,
    TicketUpdate,
)
from app.security import client_ip, current_user, intake_limiter
from app.services import knowledge
from app.services.assistant import Assistant
from app.services.tickets import add_comment, create_ticket, to_detail, to_out, triage_out, update_ticket
from app.services.triage import LOW_CONFIDENCE

router = APIRouter(prefix="/api/tickets", tags=["chamados"])
public_router = APIRouter(prefix="/api/public", tags=["público"])


@lru_cache
def get_assistant() -> Assistant:
    """Uma instância por processo: reaproveita a conexão HTTP com o Gemini."""
    return Assistant(get_settings())


def _load(db: Session, ticket_id: int) -> Ticket:
    ticket = db.scalar(
        select(Ticket)
        .where(Ticket.id == ticket_id)
        .options(selectinload(Ticket.events).selectinload(TicketEvent.author), selectinload(Ticket.customer))
    )
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado não encontrado.")
    return ticket


@router.get("", response_model=Page[TicketOut])
def list_tickets(
    status_: list[Status] | None = Query(default=None, alias="status"),
    category: Category | None = None,
    priority: Priority | None = None,
    assigned_to_id: int | None = Query(default=None, gt=0),
    unassigned: bool = False,
    needs_review: bool = False,
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    query = select(Ticket).join(Ticket.customer)
    if status_:
        query = query.where(Ticket.status.in_([s.value for s in status_]))
    if category:
        query = query.where(Ticket.category == category.value)
    if priority:
        query = query.where(Ticket.priority == priority.value)
    if assigned_to_id:
        query = query.where(Ticket.assigned_to_id == assigned_to_id)
    if unassigned:
        query = query.where(Ticket.assigned_to_id.is_(None))
    if needs_review:
        query = query.where(Ticket.category_source == "model", Ticket.category_confidence < LOW_CONFIDENCE)
    if q:
        like = f"%{q.lower()}%"
        conditions = [func.lower(Ticket.subject).like(like), func.lower(Customer.name).like(like)]
        if q.lstrip("#").isdigit():
            conditions.append(Ticket.id == int(q.lstrip("#")))
        query = query.where(or_(*conditions))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(
        query.options(selectinload(Ticket.customer), selectinload(Ticket.assigned_to))
        .order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    return Page[TicketOut](items=[to_out(t) for t in rows], total=total, page=page, size=size)


@router.post("", response_model=TicketCreated, status_code=status.HTTP_201_CREATED)
def open_ticket(body: TicketIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    customer = db.get(Customer, body.customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado.")
    ticket, result = create_ticket(db, customer, body.subject, body.description, body.channel.value, user)
    return TicketCreated(ticket=to_detail(_load(db, ticket.id)), triage=triage_out(result))


@router.get("/{ticket_id}", response_model=TicketDetail)
def get_ticket(ticket_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    return to_detail(_load(db, ticket_id))


@router.patch("/{ticket_id}", response_model=TicketDetail)
def patch_ticket(ticket_id: int, body: TicketUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ticket = update_ticket(db, _load(db, ticket_id), body, user)
    return to_detail(_load(db, ticket.id))


@router.post("/{ticket_id}/comments", response_model=TicketDetail, status_code=status.HTTP_201_CREATED)
def comment(ticket_id: int, body: CommentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ticket = add_comment(db, _load(db, ticket_id), body.message, body.is_internal, body.from_customer, user)
    return to_detail(_load(db, ticket.id))


@router.post("/{ticket_id}/assistant/reply", response_model=AssistantOut, tags=["assistente"])
def suggest_reply(
    ticket_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    assistant: Assistant = Depends(get_assistant),
):
    ticket = _load(db, ticket_id)
    matches = knowledge.search(db, f"{ticket.subject} {ticket.description}", category=ticket.category)
    reply = assistant.suggest_reply(ticket, matches, user.full_name)
    ticket.events.append(
        TicketEvent(
            type=EventType.AI_SUGGESTION.value, author_id=user.id, is_internal=True,
            message=f"Sugestão de resposta gerada ({reply.provider}).",
        )
    )
    db.commit()
    return AssistantOut(text=reply.text, provider=reply.provider, sources=reply.sources)


@router.post("/{ticket_id}/assistant/summary", response_model=AssistantOut, tags=["assistente"])
def summarize(
    ticket_id: int,
    _: User = Depends(current_user),
    db: Session = Depends(get_db),
    assistant: Assistant = Depends(get_assistant),
):
    reply = assistant.summarize(_load(db, ticket_id))
    return AssistantOut(text=reply.text, provider=reply.provider, sources=reply.sources)


@public_router.post("/tickets", response_model=PublicTicketCreated, status_code=status.HTTP_201_CREATED)
def public_ticket(body: PublicTicketIn, request: Request, db: Session = Depends(get_db)):
    """Formulário de suporte sem login. Limite de 10 chamados por hora por IP."""
    key = client_ip(request)
    if intake_limiter.blocked(key):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Limite de chamados atingido.")
    intake_limiter.fail(key)
    email = body.email.lower()
    customer = db.scalar(select(Customer).where(Customer.email == email))
    if customer is None:
        customer = Customer(name=body.name, email=email)
        db.add(customer)
        db.flush()
    ticket, result = create_ticket(db, customer, body.subject, body.description, "web", None)
    return PublicTicketCreated(
        protocol=ticket.id,
        category=result.category,
        priority=result.priority,
        message=f"Chamado #{ticket.id} aberto. Você receberá o retorno no e-mail informado.",
    )
