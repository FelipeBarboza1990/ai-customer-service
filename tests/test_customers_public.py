from sqlalchemy import func, select

from app.models import Customer, Ticket


def test_customer_crud_and_duplicate_email(client, agent_headers):
    r = client.post(
        "/api/customers",
        headers=agent_headers,
        json={"name": "  Maria Teste ", "email": "Maria@Example.com", "phone": "(21) 98888-7777"},
    )
    assert r.status_code == 201
    created = r.json()
    assert created["name"] == "Maria Teste" and created["email"] == "maria@example.com"
    dup = client.post("/api/customers", headers=agent_headers, json={"name": "Outra", "email": "MARIA@example.com"})
    assert dup.status_code == 409
    r = client.patch(f"/api/customers/{created['id']}", headers=agent_headers, json={"company": "Padaria Exemplo"})
    assert r.json()["company"] == "Padaria Exemplo"
    found = client.get("/api/customers?q=padaria", headers=agent_headers).json()
    assert [c["id"] for c in found["items"]] == [created["id"]]


def test_customer_validation(client, agent_headers):
    assert (
        client.post("/api/customers", headers=agent_headers, json={"name": "A", "email": "x@example.com"}).status_code
        == 422
    )
    assert (
        client.post("/api/customers", headers=agent_headers, json={"name": "Nome", "email": "invalido"}).status_code
        == 422
    )
    r = client.post(
        "/api/customers", headers=agent_headers, json={"name": "Nome", "email": "a@example.com", "phone": "abc"}
    )
    assert r.status_code == 422


def test_customer_detail_counts_open_tickets(client, agent_headers, customer, open_ticket):
    first = open_ticket()["ticket"]["id"]
    open_ticket()
    client.patch(f"/api/tickets/{first}", headers=agent_headers, json={"status": "closed"})
    detail = client.get(f"/api/customers/{customer.id}", headers=agent_headers).json()
    assert (detail["tickets_total"], detail["tickets_open"]) == (2, 1)
    assert len(client.get(f"/api/customers/{customer.id}/tickets", headers=agent_headers).json()) == 2


PUBLIC = {
    "name": "Joana Exemplo",
    "email": "Joana@Example.com",
    "subject": "Não consigo entrar",
    "description": "Esqueci minha senha e o link de recuperação não chega no e-mail",
}


def test_public_form_creates_customer_and_classified_ticket(client, db):
    r = client.post("/api/public/tickets", json=PUBLIC)
    assert r.status_code == 201
    body = r.json()
    assert body["category"] == "account"
    assert f"#{body['protocol']}" in body["message"]
    again = client.post("/api/public/tickets", json=PUBLIC | {"email": "joana@example.com"})
    assert again.status_code == 201
    assert db.scalar(select(func.count()).select_from(Customer)) == 1
    assert db.scalar(select(func.count()).select_from(Ticket)) == 2


def test_public_form_is_rate_limited(client):
    for _ in range(10):
        assert client.post("/api/public/tickets", json=PUBLIC).status_code == 201
    assert client.post("/api/public/tickets", json=PUBLIC).status_code == 429


def test_public_form_validates_input(client):
    assert client.post("/api/public/tickets", json=PUBLIC | {"email": "sem-arroba"}).status_code == 422
    assert client.post("/api/public/tickets", json=PUBLIC | {"description": "oi"}).status_code == 422
