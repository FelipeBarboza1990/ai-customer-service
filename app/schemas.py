"""Contratos da API (entrada validada e saída)."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.models import Category, Channel, Priority, Role, Status

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9()+\-\s]{8,20}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=5000)]
Subject = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=160)]
Username = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z0-9_.-]{3,40}$")]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- auth / usuários ----------


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=128)


class UserOut(ORM):
    id: int
    username: str
    full_name: str
    role: Role
    is_active: bool


class UserCreate(BaseModel):
    username: Username
    full_name: Name
    password: str = Field(min_length=8, max_length=128)
    role: Role = Role.AGENT


class UserUpdate(BaseModel):
    full_name: Name | None = None
    role: Role | None = None
    is_active: bool | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - tipo do token OAuth2, não é senha
    user: UserOut


# ---------- clientes ----------


class CustomerIn(BaseModel):
    name: Name
    email: EmailStr
    phone: Phone | None = None
    company: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None


class CustomerUpdate(BaseModel):
    name: Name | None = None
    email: EmailStr | None = None
    phone: Phone | None = None
    company: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None


class CustomerOut(ORM):
    id: int
    name: str
    email: str
    phone: str | None
    company: str | None
    created_at: datetime


class CustomerDetail(CustomerOut):
    tickets_total: int
    tickets_open: int


# ---------- chamados ----------


class TicketIn(BaseModel):
    customer_id: int = Field(gt=0)
    subject: Subject
    description: Text
    channel: Channel = Channel.WEB


class PublicTicketIn(BaseModel):
    """Formulário público de suporte: o cliente se identifica pelo e-mail."""

    name: Name
    email: EmailStr
    subject: Subject
    description: Text


class TicketUpdate(BaseModel):
    status: Status | None = None
    priority: Priority | None = None
    category: Category | None = None
    assigned_to_id: int | None = Field(default=None, gt=0)
    unassign: bool = False


class CommentIn(BaseModel):
    message: Text
    is_internal: bool = False
    from_customer: bool = False


class EventOut(ORM):
    id: int
    type: str
    message: str | None
    from_value: str | None
    to_value: str | None
    is_internal: bool
    created_at: datetime
    author_name: str | None = None


class TicketOut(ORM):
    id: int
    subject: str
    channel: Channel
    category: Category
    category_confidence: float | None
    category_source: str
    needs_review: bool
    priority: Priority
    status: Status
    customer_id: int
    customer_name: str
    assigned_to_id: int | None
    assigned_to_name: str | None
    created_at: datetime
    updated_at: datetime
    first_response_at: datetime | None
    resolved_at: datetime | None
    sla_due_at: datetime
    sla_breached: bool


class TicketDetail(TicketOut):
    description: str
    customer_email: str
    events: list[EventOut]


class TriageOut(BaseModel):
    category: Category
    confidence: float
    needs_review: bool
    priority: Priority
    reasons: list[str]


class TicketCreated(BaseModel):
    ticket: TicketDetail
    triage: TriageOut


class PublicTicketCreated(BaseModel):
    protocol: int
    category: Category
    priority: Priority
    message: str


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    size: int


# ---------- assistente / conhecimento ----------


class AskIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class AssistantOut(BaseModel):
    text: str
    provider: str
    sources: list[dict] = []


class ArticleIn(BaseModel):
    title: Subject
    category: Category
    content: Text


class ArticleOut(ORM):
    id: int
    title: str
    category: Category
    content: str
