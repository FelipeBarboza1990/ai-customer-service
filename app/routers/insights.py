"""Dashboard, base de conhecimento e perguntas ao assistente."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Category, KnowledgeArticle, User
from app.routers.tickets import get_assistant
from app.schemas import ArticleIn, ArticleOut, AskIn, AssistantOut
from app.security import current_user, require_admin
from app.services import knowledge, metrics
from app.services.assistant import Assistant

router = APIRouter(prefix="/api", tags=["indicadores e conhecimento"])


@router.get("/dashboard", summary="Indicadores de atendimento do período")
def dashboard(
    days: int = Query(default=30, ge=7, le=180), _: User = Depends(current_user), db: Session = Depends(get_db)
):
    return metrics.dashboard(db, days=days)


@router.get("/knowledge", response_model=list[ArticleOut])
def list_articles(category: Category | None = None, _: User = Depends(current_user), db: Session = Depends(get_db)):
    query = select(KnowledgeArticle).order_by(KnowledgeArticle.category, KnowledgeArticle.title)
    if category:
        query = query.where(KnowledgeArticle.category == category.value)
    return db.scalars(query).all()


@router.post("/knowledge", response_model=ArticleOut, status_code=status.HTTP_201_CREATED)
def create_article(body: ArticleIn, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    article = KnowledgeArticle(title=body.title, category=body.category.value, content=body.content)
    db.add(article)
    db.commit()
    db.refresh(article)
    return article


@router.delete("/knowledge/{article_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_article(article_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    article = db.get(KnowledgeArticle, article_id)
    if article is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artigo não encontrado.")
    db.delete(article)
    db.commit()


@router.post("/assistant/ask", response_model=AssistantOut, tags=["assistente"])
def ask(
    body: AskIn,
    _: User = Depends(current_user),
    db: Session = Depends(get_db),
    assistant: Assistant = Depends(get_assistant),
):
    matches = knowledge.search(db, body.question, limit=3)
    reply = assistant.answer(body.question, matches)
    return AssistantOut(text=reply.text, provider=reply.provider, sources=reply.sources)


@router.get("/assistant/status", tags=["assistente"])
def assistant_status(_: User = Depends(current_user)):
    settings = get_settings()
    return {
        "provider": "gemini" if settings.gemini_api_key else "offline",
        "model": settings.gemini_model if settings.gemini_api_key else None,
    }
