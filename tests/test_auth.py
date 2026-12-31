from app.models import User
from tests.conftest import PASSWORD, bearer


def cookie_login(client, username="agente"):
    r = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": client.cookies.get("csrf_token")}


def test_cookie_login_sets_httponly_session_and_readable_csrf(client, users):
    r = client.post("/api/auth/login", json={"username": "AGENTE", "password": PASSWORD})
    assert r.status_code == 200
    cookies = r.headers.get_list("set-cookie")
    access = next(c for c in cookies if c.startswith("access_token="))
    csrf = next(c for c in cookies if c.startswith("csrf_token="))
    assert "HttpOnly" in access and "SameSite=lax" in access
    assert "HttpOnly" not in csrf
    assert client.get("/api/auth/me").json()["username"] == "agente"


def test_wrong_password_is_rejected_without_revealing_which_field(client, users):
    wrong_pwd = client.post("/api/auth/login", json={"username": "agente", "password": "errada"})
    no_user = client.post("/api/auth/login", json={"username": "ninguem", "password": "errada"})
    assert wrong_pwd.status_code == no_user.status_code == 401
    assert wrong_pwd.json() == no_user.json()


def test_login_is_rate_limited_and_blocks_even_the_right_password(client, users):
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "agente", "password": "x"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": "agente", "password": PASSWORD})
    assert r.status_code == 429


def test_cookie_session_requires_csrf_header_on_writes(client, users, customer):
    headers = cookie_login(client)
    body = {"name": "Novo Cliente", "email": "novo@example.com"}
    assert client.post("/api/customers", json=body).status_code == 403
    assert client.post("/api/customers", json=body, headers={"X-CSRF-Token": "forjado"}).status_code == 403
    assert client.post("/api/customers", json=body, headers=headers).status_code == 201


def test_bearer_token_does_not_need_csrf(client, agent_headers):
    r = client.post("/api/customers", headers=agent_headers, json={"name": "Via API", "email": "api@example.com"})
    assert r.status_code == 201


def test_api_requires_authentication(client, users):
    assert client.get("/api/tickets").status_code == 401
    assert client.get("/api/dashboard", headers={"Authorization": "Bearer token-invalido"}).status_code == 401


def test_logout_clears_session(client, users):
    headers = cookie_login(client)
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_only_admin_manages_users(client, agent_headers, admin_headers):
    body = {"username": "nova.agente", "full_name": "Nova Agente", "password": "senha-forte-123"}
    assert client.post("/api/users", headers=agent_headers, json=body).status_code == 403
    created = client.post("/api/users", headers=admin_headers, json=body)
    assert created.status_code == 201 and created.json()["role"] == "agent"
    assert client.post("/api/users", headers=admin_headers, json=body).status_code == 409


def test_deactivated_user_loses_access_immediately(client, users, admin_headers):
    agent_headers = bearer(client, "agente")
    r = client.patch(f"/api/users/{users['agent'].id}", headers=admin_headers, json={"is_active": False})
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=agent_headers).status_code == 401
    assert client.post("/api/auth/login", json={"username": "agente", "password": PASSWORD}).status_code == 401


def test_admin_cannot_lock_themselves_out(client, users, admin_headers):
    r = client.patch(f"/api/users/{users['admin'].id}", headers=admin_headers, json={"is_active": False})
    assert r.status_code == 409
    r = client.patch(f"/api/users/{users['admin'].id}", headers=admin_headers, json={"role": "agent"})
    assert r.status_code == 409


def test_passwords_are_stored_hashed(db, users):
    stored = db.get(User, users["agent"].id).password_hash
    assert PASSWORD not in stored and stored.startswith("$2")


def test_panel_pages_redirect_to_login_and_block_open_redirect(client, users):
    r = client.get("/tickets", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/tickets"
    page = client.get("/login?next=//evil.example.com")
    assert 'data-next="/"' in page.text
    cookie_login(client)
    assert client.get("/login?next=https://evil.example.com", follow_redirects=False).headers["location"] == "/"


def test_security_headers(client):
    r = client.get("/health")
    assert r.json() == {"status": "ok"}
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "script-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_demo_users_cannot_be_locked_out_in_demo_mode(client, users, admin_headers, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "demo_mode", True)
    r = client.patch(f"/api/users/{users['agent'].id}", headers=admin_headers, json={"is_active": False})
    assert r.status_code == 200  # "agente" não é usuário da demo
    r = client.patch(f"/api/users/{users['admin'].id}", headers=admin_headers, json={"full_name": "Outro Nome"})
    assert r.status_code == 403


def test_hsts_only_when_serving_over_https(client, monkeypatch):
    from app.config import get_settings

    assert "Strict-Transport-Security" not in client.get("/health").headers
    monkeypatch.setattr(get_settings(), "cookie_secure", True)
    assert client.get("/health").headers["Strict-Transport-Security"] == "max-age=31536000"
