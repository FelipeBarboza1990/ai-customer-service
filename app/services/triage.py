"""Triagem automática: categoria (modelo), prioridade (regras explicáveis) e prazo de SLA."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.ml.model import predict
from app.models import Category, Priority

# Abaixo deste valor, a categoria sugerida pelo modelo fica marcada para revisão do atendente.
LOW_CONFIDENCE = 0.45

BASE_PRIORITY: dict[str, Priority] = {
    Category.COMPLAINT: Priority.HIGH,
    Category.CANCELLATION: Priority.HIGH,
    Category.TECHNICAL: Priority.MEDIUM,
    Category.BILLING: Priority.MEDIUM,
    Category.ACCOUNT: Priority.MEDIUM,
    Category.SALES: Priority.LOW,
}

# Prazo de resolução por prioridade (horas). A primeira resposta tem a meta em FIRST_RESPONSE_HOURS.
SLA_HOURS: dict[Priority, int] = {Priority.URGENT: 4, Priority.HIGH: 8, Priority.MEDIUM: 24, Priority.LOW: 72}
FIRST_RESPONSE_HOURS: dict[Priority, int] = {Priority.URGENT: 1, Priority.HIGH: 2, Priority.MEDIUM: 8, Priority.LOW: 24}

URGENT_TERMS = [
    "fora do ar", "sem internet", "parou tudo", "operacao parada", "nao consigo trabalhar", "urgente",
    "procon", "juizado", "advogado", "processo judicial", "imediatamente",
]
RAISE_TERMS = [
    "duas vezes", "duplicad", "bloquead", "acesso suspeito", "nao fui eu", "absurdo", "inaceitavel",
    "terceira vez", "ninguem resolve", "ninguem resolveu", "reclame aqui",
]

_ORDER = [Priority.LOW, Priority.MEDIUM, Priority.HIGH, Priority.URGENT]


def normalize(text: str) -> str:
    """Minúsculas, sem acento e com espaços simples, para as regras não dependerem de grafia."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text)


@dataclass(frozen=True)
class TriageResult:
    category: Category
    confidence: float
    needs_review: bool
    priority: Priority
    reasons: list[str]


def decide_priority(category: Category, text: str) -> tuple[Priority, list[str]]:
    plain = normalize(text)
    priority = BASE_PRIORITY[category]
    reasons = [f"categoria {category.value}: prioridade base {priority.value}"]
    urgent = [t for t in URGENT_TERMS if t in plain]
    if urgent:
        return Priority.URGENT, [*reasons, f"termos de urgência: {', '.join(urgent)}"]
    raised = [t for t in RAISE_TERMS if t in plain]
    if raised and priority != Priority.URGENT:
        priority = _ORDER[min(_ORDER.index(priority) + 1, len(_ORDER) - 1)]
        reasons.append(f"agravantes: {', '.join(raised)}")
    return priority, reasons


def triage(subject: str, description: str) -> TriageResult:
    text = f"{subject}. {description}"
    prediction = predict(text)
    category = Category(prediction.category)
    priority, reasons = decide_priority(category, text)
    return TriageResult(
        category=category,
        confidence=prediction.confidence,
        needs_review=prediction.confidence < LOW_CONFIDENCE,
        priority=priority,
        reasons=reasons,
    )


def sla_due(created_at: datetime, priority: Priority | str) -> datetime:
    return created_at + timedelta(hours=SLA_HOURS[Priority(priority)])
