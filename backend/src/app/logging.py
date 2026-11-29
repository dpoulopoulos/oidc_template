import logging
import sys

from app.core.config import settings

LOG_LEVELS = {
    "local": logging.DEBUG,
    "staging": logging.INFO,
    "production": logging.WARNING,
}

logging.basicConfig(
    level=LOG_LEVELS.get(settings.ENVIRONMENT, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)


def get_logger(name: str) -> logging.Logger:
    """Get a logger with the given name.

    Args:
        name: The logger name, usually the calling module's __name__.

    Returns:
        A logger that uses the application's logging configuration.
    """
    return logging.getLogger(name)
