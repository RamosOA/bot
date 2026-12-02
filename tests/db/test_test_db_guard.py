import pytest

from botapuestas.db.session import ensure_disposable_test_database

APP = "postgresql+psycopg://bot:bot@localhost:5434/botapuestas"


def test_guard_accepts_separate_test_database():
    ensure_disposable_test_database(
        "postgresql+psycopg://bot:bot@localhost:5434/botapuestas_test", APP
    )


@pytest.mark.parametrize(
    "test_url",
    [
        APP,  # the application database itself
        "postgresql+psycopg://bot:bot@localhost:5434/postgres",
        "postgresql+psycopg://bot:bot@localhost:5434/botapuestas_testing",
    ],
)
def test_guard_rejects_non_test_database(test_url):
    with pytest.raises(ValueError, match="_test"):
        ensure_disposable_test_database(test_url, APP)


def test_guard_rejects_test_database_equal_to_app_database():
    same = "postgresql+psycopg://bot:bot@localhost:5434/botapuestas_test"
    with pytest.raises(ValueError, match="DATABASE_URL"):
        ensure_disposable_test_database(same, same)
