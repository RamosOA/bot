from pathlib import Path

import pytest

from botapuestas.config import Settings


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in ("DATABASE_URL", "TEST_DATABASE_URL", "CACHE_DIR", "BANKROLL_VIRTUAL_COP"):
        monkeypatch.delenv(var, raising=False)


def test_settings_defaults():
    s = Settings(_env_file=None)
    assert s.bankroll_virtual_cop == 1_000_000
    assert s.cache_dir == Path("data/cache")
    assert s.database_url == "postgresql+psycopg://bot:bot@localhost:5433/botapuestas"
    assert s.test_database_url.endswith(":5433/botapuestas_test")


def test_settings_reads_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "x")
    assert Settings(_env_file=None).database_url == "x"
