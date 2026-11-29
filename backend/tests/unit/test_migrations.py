from sqlalchemy import inspect
from sqlmodel import Session

from app.core.config import settings


def test_the_tests_run_on_the_migrated_test_database(db_session: Session) -> None:
    connection = db_session.connection()

    # Never the database from .env: the tests must not touch dev data.
    assert connection.engine.url.database != settings.POSTGRES_DB
    # Alembic creates its version table on the first upgrade, even when there are no revisions yet.
    assert inspect(connection).has_table("alembic_version")
