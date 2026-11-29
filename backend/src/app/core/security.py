import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum

import jwt

from app.core.config import settings
from app.exceptions import AuthenticationError

# Only this backend creates and checks the tokens, so a shared secret is enough.
ALGORITHM = "HS256"
REQUIRED_CLAIMS = ["sub", "type", "iat", "exp"]


class TokenType(StrEnum):
    """The kinds of token the backend issues. A token of one kind is refused where another is expected."""

    # The Bearer token that the frontend sends on every request.
    SESSION = "session"
    # A short-lived token in the OAuth callback's redirect URL. The frontend swaps it for a session
    # token, so the session token never goes in a URL.
    LOGIN_CODE = "login_code"


def create_token(user_id: uuid.UUID, token_type: TokenType, expires_delta: timedelta) -> str:
    """Create a signed token for a user.

    Args:
        user_id: The user the token is for.
        token_type: The kind of token.
        expires_delta: How long the token is valid for.

    Returns:
        The encoded token.
    """
    now = datetime.now(UTC)
    claims = {"sub": str(user_id), "type": token_type.value, "iat": now, "exp": now + expires_delta}
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=ALGORITHM)


def create_session_token(user_id: uuid.UUID) -> str:
    """Create a session token, valid for SESSION_TOKEN_EXPIRE_HOURS.

    Args:
        user_id: The user the token is for.

    Returns:
        The encoded token.
    """
    return create_token(user_id, TokenType.SESSION, timedelta(hours=settings.SESSION_TOKEN_EXPIRE_HOURS))


def create_login_code(user_id: uuid.UUID) -> str:
    """Create a login code, valid for LOGIN_CODE_EXPIRE_SECONDS.

    The code can be used more than once until it expires. The short lifetime is the trade-off for
    not storing codes in the database.

    Args:
        user_id: The user the code is for.

    Returns:
        The encoded code.
    """
    return create_token(user_id, TokenType.LOGIN_CODE, timedelta(seconds=settings.LOGIN_CODE_EXPIRE_SECONDS))


def decode_token(token: str, expected_type: TokenType) -> uuid.UUID:
    """Check a token and read the user ID from it.

    Args:
        token: The encoded token.
        expected_type: The kind of token the caller accepts.

    Returns:
        The ID of the user the token is for.

    Raises:
        AuthenticationError: If the signature is wrong, the token expired, a claim is missing, the
            type is not the expected one, or the subject is not a UUID. The error does not say which.
    """
    try:
        claims = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM], options={"require": REQUIRED_CLAIMS})
        if claims["type"] != expected_type.value:
            raise AuthenticationError
        return uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise AuthenticationError from exc
