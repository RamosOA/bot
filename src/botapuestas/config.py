"""Configuración de la aplicación, cargada desde variables de entorno / `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://bot:bot@localhost:5434/botapuestas"
    test_database_url: str = "postgresql+psycopg://bot:bot@localhost:5434/botapuestas_test"
    cache_dir: Path = Path("data/cache")
    bankroll_virtual_cop: int = 1_000_000


@lru_cache
def get_settings() -> Settings:
    return Settings()
