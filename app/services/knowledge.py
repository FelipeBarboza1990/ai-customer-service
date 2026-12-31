"""Busca na base de conhecimento por similaridade TF-IDF (o "R" do RAG do assistente)."""

from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import KnowledgeArticle


@dataclass(frozen=True)
class Match:
    id: int
    title: str
    category: str
    content: str
    score: float


def search(db: Session, query: str, category: str | None = None, limit: int = 2) -> list[Match]:
    """Artigos mais parecidos com a pergunta. Com categoria, artigos dela ganham um pequeno bônus."""
    articles = list(db.scalars(select(KnowledgeArticle).order_by(KnowledgeArticle.id)))
    if not articles or not query.strip():
        return []
    corpus = [f"{a.title}. {a.content}" for a in articles]
    vectorizer = TfidfVectorizer(strip_accents="unicode", lowercase=True, ngram_range=(1, 2), sublinear_tf=True)
    matrix = vectorizer.fit_transform([*corpus, query])
    scores = cosine_similarity(matrix[-1], matrix[:-1])[0]
    ranked = []
    for article, score in zip(articles, scores, strict=True):
        bonus = 0.15 if category and article.category == category else 0.0
        ranked.append((float(score) + bonus, article))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [
        Match(a.id, a.title, a.category, a.content, round(s, 4)) for s, a in ranked[:limit] if s > 0.02
    ]
