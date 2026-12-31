"""Páginas do painel (HTML renderizado no servidor; os dados vêm da API via JavaScript)."""

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.security import ACCESS_COOKIE, user_from_token

templates = Jinja2Templates(directory=Path(__file__).resolve().parents[1] / "templates")
router = APIRouter(include_in_schema=False)

PAGES = {
    "/": ("dashboard.html", "Dashboard"),
    "/tickets": ("tickets.html", "Chamados"),
    "/customers": ("customers.html", "Clientes"),
    "/assistant": ("assistant.html", "Assistente"),
    "/knowledge": ("knowledge.html", "Base de conhecimento"),
}


def _session_user(request: Request, db: Session) -> User | None:
    token = request.cookies.get(ACCESS_COOKIE)
    return user_from_token(db, token) if token else None


def _context(request: Request, user: User | None, title: str, **extra) -> dict:
    settings = get_settings()
    return {
        "request": request,
        "user": user,
        "title": title,
        "demo_mode": settings.demo_mode,
        # A senha da demo pública só aparece com DEMO_MODE ligado (dados fictícios, banco descartável).
        "demo_password": settings.demo_password if settings.demo_mode else "",
        "ai_provider": "Gemini" if settings.gemini_api_key else "offline",
        **extra,
    }


def _page(path: str):
    template, title = PAGES[path]

    def view(request: Request, db: Session = Depends(get_db)):
        user = _session_user(request, db)
        if user is None:
            return RedirectResponse(f"/login?next={path}", status_code=303)
        return templates.TemplateResponse(request, template, _context(request, user, title))

    return view


for _path in PAGES:
    router.add_api_route(_path, _page(_path), methods=["GET"], response_class=HTMLResponse)


@router.get("/tickets/{ticket_id}", response_class=HTMLResponse)
def ticket_page(ticket_id: int, request: Request, db: Session = Depends(get_db)):
    user = _session_user(request, db)
    if user is None:
        return RedirectResponse(f"/login?next=/tickets/{ticket_id}", status_code=303)
    return templates.TemplateResponse(
        request, "ticket_detail.html", _context(request, user, f"Chamado #{ticket_id}", ticket_id=ticket_id)
    )


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/", db: Session = Depends(get_db)):
    safe_next = next if next.startswith("/") and not next.startswith("//") else "/"
    if _session_user(request, db):
        return RedirectResponse(safe_next, status_code=303)
    return templates.TemplateResponse(request, "login.html", _context(request, None, "Entrar", next=safe_next))


@router.get("/suporte", response_class=HTMLResponse)
def support_form(request: Request):
    return templates.TemplateResponse(request, "support.html", _context(request, None, "Abrir chamado"))
