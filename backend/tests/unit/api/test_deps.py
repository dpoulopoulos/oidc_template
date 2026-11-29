from sqlmodel import Session

from app.api.deps import get_db, get_oauth_registry
from app.core.db import engine
from app.providers import oauth_registry


def test_gives_a_session_on_the_app_engine() -> None:
    sessions = get_db()

    session = next(sessions)

    assert isinstance(session, Session)
    assert session.get_bind() is engine
    sessions.close()


def test_gives_the_app_oauth_registry() -> None:
    assert get_oauth_registry() is oauth_registry
