from sqlmodel import SQLModel

# Alembic reads SQLModel.metadata from this package. Import every table model here,
# or autogenerate will not see it.


class Message(SQLModel):
    """A response that carries only a human-readable message."""

    message: str


__all__ = [
    "Message",
    "SQLModel",
]
