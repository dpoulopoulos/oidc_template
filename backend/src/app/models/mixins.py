import uuid
from datetime import UTC, datetime

from sqlalchemy import func
from sqlmodel import Field


class PrimaryKeyMixin:
    """Add a UUID primary key."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)


class CreatedAtMixin:
    """Add a creation timestamp, set by the application and by the database."""

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column_kwargs={"server_default": func.now()},
    )


class UpdatedAtMixin:
    """Add a timestamp that the database sets on every update."""

    updated_at: datetime | None = Field(default=None, sa_column_kwargs={"onupdate": func.now()})
