"""Dados de DEMONSTRAÇÃO: atendentes, clientes e chamados fictícios, com datas relativas ao momento da carga.

Uso: python -m app.seed   (só carrega se o banco estiver vazio)
Os textos dos chamados misturam o gerador sintético do classificador com as frases escritas à mão de
data/demo (eval e holdout), para que o modelo erre como erraria na prática e haja chamados a revisar.
Nomes e e-mails são inventados (@example.com). Classificação e prioridade passam pelo modelo e pelas regras reais.
"""

import json
import random
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import Base, SessionLocal, engine
from app.ml.dataset import DETAILS, OPENINGS, PROBLEMS
from app.ml.model import EVAL_PATH, load_csv
from app.models import (
    Customer,
    EventType,
    KnowledgeArticle,
    Role,
    Status,
    Ticket,
    TicketEvent,
    User,
    utcnow,
)
from app.security import hash_password
from app.services.triage import FIRST_RESPONSE_HOURS, sla_due, triage

KB_PATH = Path(__file__).resolve().parents[1] / "data" / "demo" / "knowledge_base.json"

AGENTS = [
    ("admin", "Marina Costa", Role.ADMIN),
    ("camila", "Camila Rocha", Role.AGENT),
    ("bruno", "Bruno Lima", Role.AGENT),
    ("diego", "Diego Santos", Role.AGENT),
]
FIRST = ["Ana", "Carlos", "Juliana", "Rafael", "Patrícia", "Lucas", "Fernanda", "Marcos", "Beatriz", "Thiago",
         "Larissa", "Eduardo", "Renata", "Gustavo", "Aline", "Felipe", "Camila", "Rodrigo", "Vanessa", "André"]
LAST = ["Silva", "Souza", "Oliveira", "Pereira", "Almeida", "Ferreira", "Gomes", "Ribeiro", "Martins", "Carvalho"]
COMPANIES = ["Padaria Pão Dourado", "Mercado Bom Preço", "Clínica Vida Plena", "Auto Peças Iguaçu", "Escola Saber",
             "Ótica Visão", "Pet Shop Amigo Fiel", "Construtora Base Forte", None, None, None]
CATEGORY_WEIGHTS = {"technical": 34, "billing": 24, "account": 16, "complaint": 10, "sales": 9, "cancellation": 7}
AGENT_REPLIES = {
    "billing": "Verifiquei os lançamentos e já pedi o ajuste ao financeiro. Envio a confirmação em seguida.",
    "technical": "Fiz os testes daqui e identifiquei a causa. Pode verificar se voltou a funcionar?",
    "account": "Liberei o acesso e enviei um novo link de redefinição para o e-mail cadastrado.",
    "cancellation": "Registrei a solicitação. Antes de concluir, posso oferecer uma alternativa de plano?",
    "sales": "Obrigado pelo interesse! Enviei a proposta para o seu e-mail.",
    "complaint": "Peço desculpas pelo ocorrido. Encaminhei o caso ao supervisor e acompanho pessoalmente.",
}
CUSTOMER_REPLIES = ["Obrigado, deu certo.", "Ainda não resolveu, continua igual.", "Pode confirmar por e-mail?",
                    "Recebi, vou testar e aviso."]
HANDWRITTEN_SHARE = 0.4


def _handwritten() -> dict[str, list[str]]:
    by_category: dict[str, list[str]] = {}
    for path in (EVAL_PATH, EVAL_PATH.with_name("tickets_holdout.csv")):
        for text, category in zip(*load_csv(path), strict=True):
            by_category.setdefault(category, []).append(text)
    return by_category


def _subject(text: str) -> str:
    first = text.split(",")[0].split(".")[0].strip()
    first = first if len(first) >= 12 else text
    return first if len(first) <= 80 else first[:77].rsplit(" ", 1)[0] + "..."


def _text(rng: random.Random, category: str, handwritten: dict[str, list[str]]) -> tuple[str, str]:
    if handwritten.get(category) and rng.random() < HANDWRITTEN_SHARE:
        text = rng.choice(handwritten[category])
        return _subject(text), text
    problem = rng.choice(PROBLEMS[category])
    detail = rng.choice(DETAILS[category])
    opening = rng.choice(OPENINGS)
    description = f"{opening} {problem}".strip()
    description = description[0].upper() + description[1:]
    if detail:
        # O gerador de treino junta as partes sem pontuação; aqui o texto é exibido, então vira frase.
        description = f"{description.rstrip('.!?')}. {detail[0].upper()}{detail[1:]}"
    return _subject(problem[0].upper() + problem[1:]), description


def _add_event(ticket: Ticket, kind: EventType, at: datetime, author: User | None = None, **fields) -> None:
    ticket.events.append(TicketEvent(type=kind.value, author_id=author.id if author else None, created_at=at, **fields))


def seed(db: Session, tickets: int = 260, days: int = 45, seed_value: int = 7) -> str | None:
    """Carrega os dados se o banco estiver vazio. Devolve a senha usada (None se nada foi carregado)."""
    if db.scalar(select(func.count()).select_from(User)):
        return None
    settings = get_settings()
    rng = random.Random(seed_value)
    # Sem DEMO_PASSWORD, gera uma senha aleatória (secrets), nunca previsível pela semente dos dados.
    password = settings.demo_password or secrets.token_urlsafe(9)
    pwd_hash = hash_password(password, rounds=10)

    users = [User(username=u, full_name=n, role=r.value, password_hash=pwd_hash) for u, n, r in AGENTS]
    db.add_all(users)
    agents = [u for u in users if u.role == Role.AGENT.value]

    customers = []
    used = set()
    while len(customers) < 40:
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        if name in used:
            continue
        used.add(name)
        email = name.lower().replace(" ", ".").translate(str.maketrans("áéíóúâêôãõç", "aeiouaeoaoc"))
        phone = f"(21) 9{rng.randint(1000, 9999)}-{rng.randint(1000, 9999)}"
        customers.append(Customer(name=name, email=f"{email}@example.com", company=rng.choice(COMPANIES), phone=phone))
    db.add_all(customers)

    for article in json.loads(KB_PATH.read_text(encoding="utf-8")):
        db.add(KnowledgeArticle(**article))
    db.flush()

    now = utcnow()
    categories = list(CATEGORY_WEIGHTS)
    weights = list(CATEGORY_WEIGHTS.values())
    handwritten = _handwritten()
    for _ in range(tickets):
        true_category = rng.choices(categories, weights)[0]
        subject, description = _text(rng, true_category, handwritten)
        age_hours = rng.uniform(0.5, days * 24)
        created = now - timedelta(hours=age_hours)
        result = triage(subject, description)
        ticket = Ticket(
            customer=rng.choice(customers), subject=subject, description=description,
            channel=rng.choice(["web", "email", "chat", "phone"]),
            category=result.category.value, category_confidence=result.confidence, category_source="model",
            priority=result.priority.value, status=Status.OPEN.value, created_at=created, updated_at=created,
            sla_due_at=sla_due(created, result.priority),
        )
        sla_hours = (ticket.sla_due_at - created).total_seconds() / 3600
        # Chamados antigos quase sempre já foram tratados; as pendências ficam perto da janela de SLA.
        recent = age_hours < sla_hours * 1.3
        _add_event(ticket, EventType.CREATED, created, message=description, to_value=Status.OPEN.value)
        _add_event(ticket, EventType.CLASSIFICATION, created, is_internal=True, to_value=result.category.value,
                   message=f"Classificação automática: {result.category.value} ({result.confidence:.0%}).")

        agent = rng.choice(agents)
        target = FIRST_RESPONSE_HOURS[result.priority]
        # A maioria responde dentro da meta; uma parte atrasa (para o dashboard mostrar estouros reais).
        response_delay = rng.uniform(0.1, target) if rng.random() < 0.82 else rng.uniform(target, target * 4)
        responded = created + timedelta(hours=response_delay)
        if responded < now and (not recent or rng.random() < 0.8):
            ticket.assigned_to_id = agent.id
            _add_event(ticket, EventType.ASSIGNMENT, created + timedelta(minutes=5), agent, to_value=str(agent.id),
                       message=f"Atribuído a {agent.full_name}.")
            if result.category.value != true_category and rng.random() < 0.8:
                _add_event(ticket, EventType.CLASSIFICATION, responded, agent, is_internal=True,
                           from_value=result.category.value, to_value=true_category,
                           message="Categoria revisada pelo atendente.")
                ticket.category = true_category
                ticket.category_source = "manual"
            _add_event(ticket, EventType.COMMENT, responded, agent, message=AGENT_REPLIES[ticket.category])
            _add_event(ticket, EventType.STATUS_CHANGE, responded, agent, from_value="open", to_value="in_progress")
            ticket.first_response_at = responded
            ticket.status = Status.IN_PROGRESS.value

            # Pendências ficam, em geral, dentro do prazo; poucas atrasam (as que o dashboard denuncia).
            resolve_delay = rng.uniform(response_delay, sla_hours) if rng.random() < 0.8 else rng.uniform(
                sla_hours, sla_hours * 3)
            resolved = created + timedelta(hours=max(resolve_delay, response_delay + 0.2))
            if resolved < now and rng.random() < (0.5 if recent else 0.98):
                if rng.random() < 0.5:
                    _add_event(ticket, EventType.COMMENT, resolved - timedelta(minutes=20),
                               message=rng.choice(CUSTOMER_REPLIES))
                _add_event(ticket, EventType.STATUS_CHANGE, resolved, agent, from_value="in_progress",
                           to_value="resolved")
                ticket.status = Status.RESOLVED.value
                ticket.resolved_at = resolved
                closed = resolved + timedelta(hours=rng.uniform(6, 72))
                if closed < now:
                    _add_event(ticket, EventType.STATUS_CHANGE, closed, agent, from_value="resolved", to_value="closed")
                    ticket.status = Status.CLOSED.value
            elif rng.random() < 0.3:
                _add_event(ticket, EventType.STATUS_CHANGE, responded + timedelta(minutes=30), agent,
                           from_value="in_progress", to_value="waiting_customer")
                ticket.status = Status.WAITING_CUSTOMER.value
        ticket.updated_at = max(e.created_at for e in ticket.events)
        db.add(ticket)
    db.commit()
    return password


def main() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        password = seed(db)
    if password is None:
        print("O banco já tem dados; nada foi alterado.")
    else:
        users = ", ".join(u for u, _, _ in AGENTS)
        shown = "definida em DEMO_PASSWORD" if get_settings().demo_password else password
        print(f"Dados de demonstração carregados. Usuários: {users}. Senha: {shown}")


if __name__ == "__main__":
    main()
