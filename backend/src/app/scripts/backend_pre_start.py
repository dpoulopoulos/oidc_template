import logging

from sqlalchemy import Engine
from sqlmodel import Session, select
from tenacity import after_log, before_log, retry, stop_after_attempt, wait_fixed

from app.core.db import engine
from app.logging import get_logger

logger = get_logger(__name__)

MAX_TRIES = 60 * 5  # 5 minutes
WAIT_SECONDS = 1


@retry(
    stop=stop_after_attempt(MAX_TRIES),
    wait=wait_fixed(WAIT_SECONDS),
    before=before_log(logger, logging.INFO),
    after=after_log(logger, logging.WARNING),
)
def wait_for_db(db_engine: Engine) -> None:
    """Block until the database accepts a query.

    Args:
        db_engine: The database engine.
    """
    with Session(db_engine) as session:
        session.exec(select(1))


def main() -> None:
    """Wait for the database before the migrations run."""
    logger.info("Waiting for the database...")
    wait_for_db(engine)
    logger.info("The database is ready.")


if __name__ == "__main__":
    main()
