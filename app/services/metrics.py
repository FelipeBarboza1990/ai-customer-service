"""Indicadores do dashboard.

Contagens e agrupamentos são feitos em SQL (GROUP BY), que funciona igual no PostgreSQL e no SQLite.
Tempos (primeira resposta, resolução, SLA) são calculados em Python sobre as linhas do período,
porque a aritmética de datas muda de um banco para outro.
"""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from statistics import mean

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Status, Ticket, User, _aware, utcnow
from app.services.triage import FIRST_RESPONSE_HOURS, LOW_CONFIDENCE

OPEN_STATES = (Status.OPEN.value, Status.IN_PROGRESS.value, Status.WAITING_CUSTOMER.value)


def _hours(start: datetime, end: datetime) -> float:
    return (_aware(end) - _aware(start)).total_seconds() / 3600


def _avg(values: list[float]) -> float | None:
    return round(mean(values), 1) if values else None


def _count_by(db: Session, column, *where) -> dict[str, int]:
    rows = db.execute(select(column, func.count()).where(*where).group_by(column)).all()
    return {str(key): int(total) for key, total in rows}


def dashboard(db: Session, days: int = 30, now: datetime | None = None) -> dict:
    now = now or utcnow()
    start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)

    backlog_filter = Ticket.status.in_(OPEN_STATES)
    by_status = _count_by(db, Ticket.status)
    by_category = _count_by(db, Ticket.category, backlog_filter)
    by_priority = _count_by(db, Ticket.priority, backlog_filter)

    created = list(db.scalars(select(Ticket).where(Ticket.created_at >= start)))
    resolved = list(db.scalars(select(Ticket).where(Ticket.resolved_at.is_not(None), Ticket.resolved_at >= start)))
    backlog = list(db.scalars(select(Ticket).where(backlog_filter)))

    first_response = [_hours(t.created_at, t.first_response_at) for t in created if t.first_response_at]
    first_response_ok = [
        t for t in created
        if t.first_response_at and _hours(t.created_at, t.first_response_at) <= FIRST_RESPONSE_HOURS[t.priority]
    ]
    resolution = [_hours(t.created_at, t.resolved_at) for t in resolved]
    resolved_in_sla = [t for t in resolved if not t.sla_breached]

    daily: dict[str, dict[str, int]] = {
        (start + timedelta(days=i)).date().isoformat(): {"opened": 0, "resolved": 0} for i in range(days)
    }
    for t in created:
        key = _aware(t.created_at).astimezone(UTC).date().isoformat()
        if key in daily:
            daily[key]["opened"] += 1
    for t in resolved:
        key = _aware(t.resolved_at).astimezone(UTC).date().isoformat()
        if key in daily:
            daily[key]["resolved"] += 1

    per_agent: dict[int, dict] = defaultdict(lambda: {"open": 0, "resolved": 0, "hours": []})
    for t in backlog:
        if t.assigned_to_id:
            per_agent[t.assigned_to_id]["open"] += 1
    for t in resolved:
        if t.assigned_to_id:
            per_agent[t.assigned_to_id]["resolved"] += 1
            per_agent[t.assigned_to_id]["hours"].append(_hours(t.created_at, t.resolved_at))
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(per_agent.keys())))}
    agents = sorted(
        (
            {
                "agent": names.get(agent_id, f"#{agent_id}"),
                "open": data["open"],
                "resolved": data["resolved"],
                "avg_resolution_hours": _avg(data["hours"]),
            }
            for agent_id, data in per_agent.items()
        ),
        key=lambda a: (-a["resolved"], a["agent"]),
    )

    model_classified = [t for t in created if t.category_confidence is not None]
    overridden = [t for t in model_classified if t.category_source == "manual"]

    return {
        "generated_at": now.isoformat(),
        "period_days": days,
        "kpis": {
            "backlog": len(backlog),
            "opened": len(created),
            "resolved": len(resolved),
            "backlog_sla_breached": sum(1 for t in backlog if t.sla_breached),
            "unassigned": sum(1 for t in backlog if t.assigned_to_id is None),
            "needs_review": sum(
                1 for t in backlog
                if t.category_source == "model" and (t.category_confidence or 1) < LOW_CONFIDENCE
            ),
            "avg_first_response_hours": _avg(first_response),
            "first_response_on_target_pct": round(100 * len(first_response_ok) / len(first_response), 1)
            if first_response else None,
            "avg_resolution_hours": _avg(resolution),
            "sla_compliance_pct": round(100 * len(resolved_in_sla) / len(resolved), 1) if resolved else None,
            "category_override_pct": round(100 * len(overridden) / len(model_classified), 1)
            if model_classified else None,
        },
        "by_status": by_status,
        "backlog_by_category": by_category,
        "backlog_by_priority": by_priority,
        "daily": [{"date": d, **v} for d, v in daily.items()],
        "agents": agents,
    }
