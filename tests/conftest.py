"""Fixtures compartilhadas.

Por padrão os testes usam SQLite em arquivo temporário. Para rodar contra PostgreSQL:
    TEST_DATABASE_URL=postgresql+psycopg://user:senha@localhost:5432/cs_test pytest
"""

import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="cs-tests-"))
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp / 'test.db'}"
os.environ["SECRET_KEY"] = "test-secret-key-with-enough-length-0123456789"
os.environ["DEMO_MODE"] = "false"
os.environ["GEMINI_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Customer, Role, User  # noqa: E402
from app.security import hash_password, intake_limiter, login_limiter  # noqa: E402

PASSWORD = "senha-de-teste-123"


@pytest.fixture(autouse=True)
def _clean_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    login_limiter._hits.clear()
    intake_limiter._hits.clear()
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def users(db):
    pwd = hash_password(PASSWORD, rounds=4)
    admin = User(username="admin", full_name="Admin Teste", role=Role.ADMIN.value, password_hash=pwd)
    agent = User(username="agente", full_name="Agente Teste", role=Role.AGENT.value, password_hash=pwd)
    other = User(username="outro", full_name="Outro Agente", role=Role.AGENT.value, password_hash=pwd)
    db.add_all([admin, agent, other])
    db.commit()
    return {"admin": admin, "agent": agent, "other": other}


@pytest.fixture
def customer(db):
    c = Customer(name="Cliente Exemplo", email="cliente@example.com", phone="(21) 99999-0000")
    db.add(c)
    db.commit()
    return c


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def bearer(client: TestClient, username: str) -> dict[str, str]:
    """Login pela API (OAuth2 password). Não usa cookie, então não precisa de CSRF."""
    r = client.post("/api/auth/token", data={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def agent_headers(client, users):
    return bearer(client, "agente")


@pytest.fixture
def admin_headers(client, users):
    return bearer(client, "admin")


@pytest.fixture
def open_ticket(client, agent_headers, customer):
    """Cria um chamado pela API e devolve o JSON de criação."""

    def _open(
        subject="Cobrança em duplicidade", description="Fui cobrado duas vezes na fatura deste mês, quero estorno"
    ):
        r = client.post(
            "/api/tickets",
            headers=agent_headers,
            json={"customer_id": customer.id, "subject": subject, "description": description, "channel": "email"},
        )
        assert r.status_code == 201, r.text
        return r.json()

    return _open
