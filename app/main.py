"""Aplicação FastAPI: rotas, segurança, tratamento de erros e inicialização."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.db import Base, SessionLocal, engine
from app.routers import auth, customers, insights, tickets, web

log = logging.getLogger("app")
STATIC_DIR = Path(__file__).resolve().parent / "static"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    # Sem scripts de terceiros: o Chart.js é servido de /static. 'unsafe-inline' só para estilos.
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
}
DOCS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; "
    "connect-src 'self'; frame-ancestors 'none'"
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    if settings.using_dev_secret:
        log.warning("SECRET_KEY de desenvolvimento em uso. Defina SECRET_KEY antes de publicar.")
    if settings.demo_mode:
        # Demonstração: cria as tabelas e carrega dados fictícios se o banco estiver vazio.
        # Em produção, a estrutura vem das migrações (alembic upgrade head).
        from app.seed import seed

        Base.metadata.create_all(engine)
        with SessionLocal() as db:
            if seed(db) is not None:
                log.info("Dados de demonstração carregados.")
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AI Customer Service",
        version="1.0.0",
        description=(
            "Atendimento ao cliente com classificação automática de chamados, assistente de IA, "
            "histórico, SLA e indicadores. Dados de demonstração fictícios."
        ),
        lifespan=lifespan,
    )

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
        )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.path in ("/docs", "/redoc"):
            response.headers["Content-Security-Policy"] = DOCS_CSP
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        if settings.cookie_secure:
            # Só com HTTPS (produção): o navegador passa a recusar HTTP neste domínio.
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    @app.exception_handler(IntegrityError)
    async def integrity_error(_: Request, exc: IntegrityError):
        log.info("Conflito de integridade: %s", exc.orig)
        return JSONResponse(status_code=409, content={"detail": "Operação viola uma regra de integridade dos dados."})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        log.exception("Erro não tratado em %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Erro interno. A equipe foi notificada pelo log."})

    @app.get("/health", tags=["infra"])
    def health():
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(customers.router)
    app.include_router(tickets.router)
    app.include_router(tickets.public_router)
    app.include_router(insights.router)
    app.include_router(web.router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
