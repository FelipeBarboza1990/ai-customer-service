"""Cadastro de clientes."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Customer, Ticket, User
from app.schemas import CustomerDetail, CustomerIn, CustomerOut, CustomerUpdate, Page, TicketOut
from app.security import current_user
from app.services.metrics import OPEN_STATES
from app.services.tickets import to_out

router = APIRouter(prefix="/api/customers", tags=["clientes"])


def _get(db: Session, customer_id: int) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado.")
    return customer


def _commit_unique(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Já existe cliente com este e-mail.") from None


@router.get("", response_model=Page[CustomerOut])
def list_customers(
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    query = select(Customer)
    if q:
        like = f"%{q.lower()}%"
        query = query.where(
            or_(func.lower(Customer.name).like(like), func.lower(Customer.email).like(like),
                func.lower(Customer.company).like(like))
        )
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    items = db.scalars(query.order_by(Customer.name).offset((page - 1) * size).limit(size)).all()
    return Page[CustomerOut](items=items, total=total, page=page, size=size)


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer(body: CustomerIn, _: User = Depends(current_user), db: Session = Depends(get_db)):
    customer = Customer(**body.model_dump() | {"email": body.email.lower()})
    db.add(customer)
    _commit_unique(db)
    db.refresh(customer)
    return customer


@router.get("/{customer_id}", response_model=CustomerDetail)
def get_customer(customer_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    customer = _get(db, customer_id)
    total = db.scalar(select(func.count()).where(Ticket.customer_id == customer.id))
    open_ = db.scalar(select(func.count()).where(Ticket.customer_id == customer.id, Ticket.status.in_(OPEN_STATES)))
    return CustomerDetail(**CustomerOut.model_validate(customer).model_dump(), tickets_total=total, tickets_open=open_)


@router.patch("/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: int, body: CustomerUpdate, _: User = Depends(current_user), db: Session = Depends(get_db)
):
    customer = _get(db, customer_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        if field in ("name", "email") and value is None:
            continue
        setattr(customer, field, value.lower() if field == "email" else value)
    _commit_unique(db)
    db.refresh(customer)
    return customer


@router.get("/{customer_id}/tickets", response_model=list[TicketOut])
def customer_tickets(customer_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    customer = _get(db, customer_id)
    tickets = db.scalars(select(Ticket).where(Ticket.customer_id == customer.id).order_by(Ticket.created_at.desc()))
    return [to_out(t) for t in tickets]
