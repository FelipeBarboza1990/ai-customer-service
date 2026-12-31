from datetime import timedelta

from app.models import Ticket, _aware
from app.services.triage import SLA_HOURS


def test_new_ticket_is_classified_prioritized_and_gets_sla(client, open_ticket, db):
    data = open_ticket()
    ticket, triage = data["ticket"], data["triage"]
    assert triage["category"] == "billing"
    # "duas vezes" é agravante: billing (média) sobe para alta.
    assert triage["priority"] == "high"
    assert any("agravantes" in r for r in triage["reasons"])
    stored = db.get(Ticket, ticket["id"])
    assert _aware(stored.sla_due_at) - _aware(stored.created_at) == timedelta(hours=SLA_HOURS["high"])
    assert [e["type"] for e in ticket["events"]] == ["created", "classification"]


def test_urgent_terms_set_urgent_priority(open_ticket):
    data = open_ticket("Sistema fora do ar", "Desde cedo o sistema está fora do ar e a operação parada na loja")
    assert data["triage"]["category"] == "technical"
    assert data["triage"]["priority"] == "urgent"


def test_validation_errors_return_422(client, agent_headers, customer):
    r = client.post(
        "/api/tickets", headers=agent_headers, json={"customer_id": customer.id, "subject": "Oi", "description": "x"}
    )
    assert r.status_code == 422
    r = client.post(
        "/api/tickets",
        headers=agent_headers,
        json={"customer_id": 999, "subject": "Assunto", "description": "Descrição ok"},
    )
    assert r.status_code == 404


def test_status_flow_records_first_response_and_resolution(client, agent_headers, open_ticket):
    tid = open_ticket()["ticket"]["id"]
    r = client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"status": "in_progress"})
    assert r.status_code == 200 and r.json()["first_response_at"]
    resolved = client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"status": "resolved"}).json()
    assert resolved["resolved_at"]
    reopened = client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"status": "in_progress"}).json()
    assert reopened["resolved_at"] is None
    client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"status": "resolved"})
    closed = client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"status": "closed"})
    assert closed.json()["status"] == "closed"
    changes = [(e["from_value"], e["to_value"]) for e in closed.json()["events"] if e["type"] == "status_change"]
    assert changes == [
        ("open", "in_progress"),
        ("in_progress", "resolved"),
        ("resolved", "in_progress"),
        ("in_progress", "resolved"),
        ("resolved", "closed"),
    ]


def test_closed_ticket_is_final(client, agent_headers, open_ticket):
    tid = open_ticket()["ticket"]["id"]
    client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"status": "closed"})
    r = client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"status": "in_progress"})
    assert r.status_code == 409
    r = client.post(f"/api/tickets/{tid}/comments", headers=agent_headers, json={"message": "Mais uma mensagem"})
    assert r.status_code == 409


def test_internal_note_does_not_count_as_first_response(client, agent_headers, open_ticket):
    tid = open_ticket()["ticket"]["id"]
    note = client.post(
        f"/api/tickets/{tid}/comments",
        headers=agent_headers,
        json={"message": "Verificar com o financeiro", "is_internal": True},
    )
    assert note.status_code == 201 and note.json()["first_response_at"] is None
    reply = client.post(
        f"/api/tickets/{tid}/comments", headers=agent_headers, json={"message": "Já pedimos o estorno ao financeiro."}
    )
    assert reply.json()["first_response_at"] is not None


def test_customer_message_moves_waiting_ticket_back_to_in_progress(client, agent_headers, open_ticket):
    tid = open_ticket()["ticket"]["id"]
    client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"status": "waiting_customer"})
    r = client.post(
        f"/api/tickets/{tid}/comments",
        headers=agent_headers,
        json={"message": "Segue o comprovante pedido", "from_customer": True},
    )
    body = r.json()
    assert body["status"] == "in_progress"
    customer_event = [e for e in body["events"] if e["type"] == "comment"][-1]
    assert customer_event["author_name"] is None


def test_manual_category_override_is_tracked(client, agent_headers, open_ticket):
    tid = open_ticket()["ticket"]["id"]
    r = client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"category": "complaint"})
    body = r.json()
    assert body["category"] == "complaint" and body["category_source"] == "manual"
    assert body["needs_review"] is False
    last = [e for e in body["events"] if e["type"] == "classification"][-1]
    assert (last["from_value"], last["to_value"]) == ("billing", "complaint")


def test_priority_change_recalculates_sla(client, agent_headers, open_ticket, db):
    tid = open_ticket()["ticket"]["id"]
    client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"priority": "low"})
    db.expire_all()
    t = db.get(Ticket, tid)
    assert _aware(t.sla_due_at) - _aware(t.created_at) == timedelta(hours=SLA_HOURS["low"])


def test_assignment_validation_and_unassign(client, agent_headers, open_ticket, users):
    tid = open_ticket()["ticket"]["id"]
    assert client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"assigned_to_id": 9999}).status_code == 422
    r = client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"assigned_to_id": users["other"].id})
    assert r.json()["assigned_to_name"] == "Outro Agente"
    r = client.patch(f"/api/tickets/{tid}", headers=agent_headers, json={"unassign": True})
    assert r.json()["assigned_to_id"] is None


def test_list_filters_search_and_pagination(client, agent_headers, open_ticket):
    billing = open_ticket()["ticket"]["id"]
    technical = open_ticket("Internet lenta", "A internet está muito lenta e caindo toda hora desde ontem")["ticket"][
        "id"
    ]
    client.patch(f"/api/tickets/{technical}", headers=agent_headers, json={"status": "in_progress"})

    def ids(query):
        r = client.get(f"/api/tickets?{query}", headers=agent_headers)
        assert r.status_code == 200, r.text
        return [t["id"] for t in r.json()["items"]]

    assert ids("status=open") == [billing]
    assert ids("status=open&status=in_progress") == [technical, billing]
    assert ids("category=technical") == [technical]
    assert ids(f"q=%23{billing}") == [billing]
    assert ids("q=lenta") == [technical]
    page = client.get("/api/tickets?size=1&page=2", headers=agent_headers).json()
    assert page["total"] == 2 and [t["id"] for t in page["items"]] == [billing]
    assert client.get("/api/tickets?status=invalido", headers=agent_headers).status_code == 422


def test_missing_ticket_returns_404(client, agent_headers):
    assert client.get("/api/tickets/12345", headers=agent_headers).status_code == 404
