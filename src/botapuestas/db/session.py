from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from botapuestas.config import get_settings

_factory: sessionmaker[Session] | None = None


def get_session() -> Session:
    global _factory
    if _factory is None:
        _factory = sessionmaker(create_engine(get_settings().database_url))
    return _factory()
