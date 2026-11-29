from sqlmodel import SQLModel

# Alembic reads SQLModel.metadata from this package. Import every table model here,
# or autogenerate will not see it.
from .identity import Identity, IdentityPublic, OAuthProvider, OAuthUserInfo
from .token import LinkCodeConfirm, LinkStart, LoginCodeExchange, SessionToken
from .user import User, UserPublic, UsersPublic, UserUpdate, UserUpdateMe


class Message(SQLModel):
    """A response that carries only a human-readable message."""

    message: str


__all__ = [
    "Identity",
    "IdentityPublic",
    "LinkCodeConfirm",
    "LinkStart",
    "LoginCodeExchange",
    "Message",
    "OAuthProvider",
    "OAuthUserInfo",
    "SQLModel",
    "SessionToken",
    "User",
    "UserPublic",
    "UserUpdate",
    "UserUpdateMe",
    "UsersPublic",
]
