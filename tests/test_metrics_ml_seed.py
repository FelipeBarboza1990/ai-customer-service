from datetime import timedelta

from sqlalchemy import func, select

from app.ml.evaluate import HOLDOUT_PATH, evaluate_file
from app.ml.model import get_model, predict
from app.models import Category, Customer, Ticket, User, utcnow
from app.seed import seed
from app.services.metrics import dashboard
from app.services.triage import decide_priority, sla_due


def _ticket(customer, created, priority="medium", **fields):
    return Ticket(
        customer=customer,
        subject="Assunto",
        description="Descrição",
        category="billing",
        priority=priority,
        created_at=created,
        sla_due_at=sla_due(created, priority),
        **fields,
    )


def test_dashboard_kpis_from_known_data(db, users, customer):
    now = utcnow()
    agent = users["agent"]
    two_days = now - timedelta(days=2)
    db.add_all(
        [
            # resolvido em 10 h (SLA média = 24 h): dentro do prazo; 1ª resposta em 1 h (meta 8 h)
            _ticket(
                customer,
                two_days,
                status="closed",
                assigned_to_id=agent.id,
                first_response_at=two_days + timedelta(hours=1),
                resolved_at=two_days + timedelta(hours=10),
                category_confidence=0.9,
            ),
            # resolvido em 30 h: fora do SLA; 1ª resposta em 9 h (fora da meta)
            _ticket(
                customer,
                two_days,
                status="resolved",
                assigned_to_id=agent.id,
                first_response_at=two_days + timedelta(hours=9),
                resolved_at=two_days + timedelta(hours=30),
                category_confidence=0.8,
                category_source="manual",
            ),
            # aberto, sem atendente, SLA estourado e baixa confiança
            _ticket(customer, two_days, status="open", category_confidence=0.3),
            # aberto há 1 h, dentro do prazo
            _ticket(
                customer,
                now - timedelta(hours=1),
                priority="urgent",
                status="in_progress",
                assigned_to_id=agent.id,
                category_confidence=0.95,
            ),
            # fora do período de 7 dias
            _ticket(customer, now - timedelta(days=20), status="closed", resolved_at=now - timedelta(days=19)),
        ]
    )
    db.commit()
    d = dashboard(db, days=7, now=now)
    k = d["kpis"]
    assert (k["backlog"], k["opened"], k["resolved"]) == (2, 4, 2)
    assert (k["unassigned"], k["backlog_sla_breached"], k["needs_review"]) == (1, 1, 1)
    assert k["avg_first_response_hours"] == 5.0
    assert k["first_response_on_target_pct"] == 50.0
    assert k["avg_resolution_hours"] == 20.0
    assert k["sla_compliance_pct"] == 50.0
    assert k["category_override_pct"] == 25.0
    assert d["backlog_by_priority"] == {"medium": 1, "urgent": 1}
    assert len(d["daily"]) == 7 and sum(x["opened"] for x in d["daily"]) == 4
    assert d["agents"] == [{"agent": "Agente Teste", "open": 1, "resolved": 2, "avg_resolution_hours": 20.0}]


def test_dashboard_with_empty_database(client, agent_headers):
    r = client.get("/api/dashboard?days=30", headers=agent_headers)
    assert r.status_code == 200
    k = r.json()["kpis"]
    assert k["backlog"] == 0 and k["sla_compliance_pct"] is None and k["avg_first_response_hours"] is None
    assert client.get("/api/dashboard?days=3", headers=agent_headers).status_code == 422


def test_classifier_holdout_accuracy_does_not_regress():
    # Holdout escrito à mão e nunca usado no treino. Valor medido: 77,8%. A margem evita falso alarme.
    result = evaluate_file(get_model(), HOLDOUT_PATH)
    assert result["accuracy"] >= 0.70


def test_prediction_shape():
    p = predict("quero cancelar meu plano e saber a multa")
    assert p.category == "cancellation" and 0 < p.confidence <= 1


def test_priority_rules_ignore_accents_and_case():
    priority, reasons = decide_priority(Category.BILLING, "Fui cobrado DUAS VEZES, é INACEITÁVEL")
    assert priority == "high" and "duas vezes, inaceitavel" in reasons[-1]
    assert decide_priority(Category.SALES, "Vou ao PROCON")[0] == "urgent"
    assert decide_priority(Category.SALES, "quero conhecer os planos")[0] == "low"


def test_seed_is_deterministic_and_idempotent(db, monkeypatch):
    monkeypatch.setattr("app.seed.get_settings", lambda: type("S", (), {"demo_password": "demo-teste"})())
    assert seed(db, tickets=40) == "demo-teste"
    assert seed(db, tickets=40) is None
    assert db.scalar(select(func.count()).select_from(Ticket)) == 40
    assert db.scalar(select(func.count()).select_from(Customer)) == 40
    assert db.scalar(select(func.count()).select_from(User)) == 4
    tickets = db.scalars(select(Ticket)).all()
    assert all(t.events and t.events[0].type == "created" for t in tickets)
    assert all(t.resolved_at is None or t.first_response_at <= t.resolved_at for t in tickets)
