from pathlib import Path

from alembic.config import Config
from sqlalchemy import inspect, text

from alembic import command
from app.db import Base, engine

ROOT = Path(__file__).resolve().parents[1]


def test_migrations_build_the_same_schema_as_the_models():
    cfg = Config(str(ROOT / "alembic.ini"))
    Base.metadata.drop_all(engine)
    try:
        command.upgrade(cfg, "head")
        assert {"users", "customers", "tickets", "ticket_events", "knowledge_articles"} <= set(
            inspect(engine).get_table_names()
        )
        command.check(cfg)  # falha se algum modelo mudou sem migração nova
        command.downgrade(cfg, "base")
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    finally:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
