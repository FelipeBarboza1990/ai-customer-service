"""Configuração lida de variáveis de ambiente (ou de um arquivo .env)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Valor só para desenvolvimento local; o app avisa no log quando ele está em uso.
_DEV_SECRET = "dev-only-secret-change-me-0000000000000000"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite:///./customer_service.db"
    secret_key: str = _DEV_SECRET
    token_expire_minutes: int = Field(default=120, ge=5, le=24 * 60)

    gemini_api_key: str = ""
    # Modelo leve: no plano gratuito respondeu em 0,7–2 s, contra timeouts frequentes do gemini-3.8-flash.
    gemini_model: str = "gemini-3.5-flash-lite"
    # Nível de raciocínio interno. "minimal" evita gastar tokens pensando antes de redigir uma resposta curta.
    # Vazio = padrão do modelo (use vazio para modelos que não aceitam o parâmetro).
    gemini_thinking_level: str = "minimal"
    gemini_timeout_seconds: float = 15.0

    demo_mode: bool = False
    demo_password: str = ""

    cors_origins: str = ""
    cookie_secure: bool = False

    # Tentativas de login por janela de 5 minutos, por IP e usuário.
    login_max_attempts: int = 5

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def using_dev_secret(self) -> bool:
        return self.secret_key == _DEV_SECRET


@lru_cache
def get_settings() -> Settings:
    return Settings()
