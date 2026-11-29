import json
import secrets
import warnings
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from urllib.parse import quote

from pydantic import AnyUrl, BeforeValidator, EmailStr, PostgresDsn, computed_field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Placeholder used in .env.example for values that must be replaced outside local development.
DEFAULT_SECRET = "changethis"


def parse_cors(value: Any) -> list[Any]:
    """Parse CORS origins into a list.

    pydantic-settings decodes a JSON list from an environment variable on its own, but a string passed
    to the Settings constructor arrives here as it is, so JSON-list strings are decoded here too.

    Args:
        value: A comma-separated string, a JSON-list string, or a list.

    Returns:
        The origins as a list.

    Raises:
        ValueError: If the value is not one of the accepted forms, or a JSON string is not a list.
    """
    if isinstance(value, str) and value.startswith("["):
        decoded = json.loads(value)  # json.JSONDecodeError is a ValueError
        if not isinstance(decoded, list):
            raise ValueError(value)
        return decoded
    if isinstance(value, str):
        return [origin.strip() for origin in value.split(",") if origin.strip()]
    if isinstance(value, list):
        return value
    raise ValueError(value)


class Settings(BaseSettings):
    """Application settings, loaded from the environment and the .env file at the repository root."""

    model_config = SettingsConfigDict(
        # <root>/backend/src/app/core/config.py -> parents[4] is <root>. Resolving from this file means
        # the app, alembic and the tests read the same file, whatever the working directory. In a
        # container there is no such file, so the values come from the environment only.
        env_file=Path(__file__).parents[4] / ".env",
        env_ignore_empty=False,
        extra="ignore",
    )

    # Project
    PROJECT_NAME: str
    PROJECT_ID: str
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"
    API_V1_STR: str = "/api/v1"

    # Session tokens
    SECRET_KEY: str = secrets.token_urlsafe(32)
    SESSION_TOKEN_EXPIRE_HOURS: int = 24 * 8

    # Hosts
    BACKEND_HOST: str = "http://localhost:8000"
    FRONTEND_HOST: str = "http://localhost:5173"
    BACKEND_CORS_ORIGINS: Annotated[list[AnyUrl] | str, BeforeValidator(parse_cors)] = []

    # Database
    POSTGRES_SERVER: str
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str = ""
    POSTGRES_DB: str = ""

    # The first superuser. It has no password: it is linked on its first OAuth login.
    FIRST_SUPERUSER: EmailStr

    # OAuth
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None
    OAUTH_STATE_EXPIRE_MINUTES: int = 10
    LOGIN_CODE_EXPIRE_SECONDS: int = 60
    LINK_EXPIRE_SECONDS: int = 60
    FRONTEND_AUTH_CALLBACK_PATH: str = "/auth/callback"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def all_cors_origins(self) -> list[str]:
        """Get every allowed CORS origin, including the frontend host.

        Returns:
            The configured origins plus FRONTEND_HOST, all without trailing slashes. Browsers send the
            Origin header without one, and the CORS middleware matches origins exactly.
        """
        origins = [str(origin) for origin in self.BACKEND_CORS_ORIGINS] + [self.FRONTEND_HOST]
        return [origin.rstrip("/") for origin in origins]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def SQLALCHEMY_DATABASE_URI(self) -> PostgresDsn:
        """Build the SQLAlchemy database URI.

        Returns:
            A psycopg (v3) Postgres DSN. The credentials and the database name are percent-encoded,
            because PostgresDsn.build does not encode them: a "/" or "@" would break the URL, and a "?"
            in the database name would turn the rest of the name into query parameters.
        """
        return PostgresDsn.build(
            scheme="postgresql+psycopg",
            username=quote(self.POSTGRES_USER, safe=""),
            password=quote(self.POSTGRES_PASSWORD, safe=""),
            host=self.POSTGRES_SERVER,
            port=self.POSTGRES_PORT,
            path=quote(self.POSTGRES_DB, safe=""),
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def google_enabled(self) -> bool:
        """Tell whether Google sign-in is configured.

        Returns:
            True if both the Google client ID and secret are set.
        """
        return bool(self.GOOGLE_CLIENT_ID and self.GOOGLE_CLIENT_SECRET)

    def _check_default_secret(self, var_name: str, value: str | None) -> None:
        """Reject placeholder secrets outside local development.

        Args:
            var_name: The name of the setting.
            value: The value of the setting.

        Raises:
            ValueError: If the value is the placeholder and the environment is not local.
        """
        if value != DEFAULT_SECRET:
            return

        message = f'The value of {var_name} is "{DEFAULT_SECRET}". For security, change it, at least for deployments.'
        if self.ENVIRONMENT == "local":
            warnings.warn(message, stacklevel=1)
        else:
            raise ValueError(message)

    @model_validator(mode="after")
    def _enforce_non_default_secrets(self) -> Self:
        """Check every secret setting for the placeholder value.

        Returns:
            The validated settings.
        """
        self._check_default_secret("SECRET_KEY", self.SECRET_KEY)
        self._check_default_secret("POSTGRES_PASSWORD", self.POSTGRES_PASSWORD)
        self._check_default_secret("GOOGLE_CLIENT_SECRET", self.GOOGLE_CLIENT_SECRET)
        return self


settings = Settings()
