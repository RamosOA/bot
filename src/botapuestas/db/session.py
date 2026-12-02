from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from botapuestas.config import get_settings

_factory: sessionmaker[Session] | None = None


def get_session() -> Session:
    global _factory
    if _factory is None:
        _factory = sessionmaker(create_engine(get_settings().database_url))
    return _factory()


def ensure_disposable_test_database(test_url: str, app_url: str) -> None:
    """Raise ``ValueError`` unless ``test_url`` is safe to wipe (the test suite drops its schema).

    The database name must end in ``_test`` and differ from the application database.
    """
    test_db = make_url(test_url).database or ""
    app_db = make_url(app_url).database or ""
    if not test_db.endswith("_test"):
        raise ValueError(
            f"TEST_DATABASE_URL apunta a la base {test_db!r}, cuyo nombre no termina en '_test'; "
            "los tests borran su esquema, así que se aborta"
        )
    if test_db == app_db:
        raise ValueError(
            f"TEST_DATABASE_URL y DATABASE_URL apuntan a la misma base {test_db!r}; "
            "los tests borran su esquema, así que se aborta"
        )
