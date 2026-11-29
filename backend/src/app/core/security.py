import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

import jwt
from pydantic import BaseModel, EmailStr, StrictBool, StrictStr

from app.core.config import settings
from app.exceptions import AuthenticationError
from app.models import OAuthProvider, OAuthUserInfo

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
    # A short-lived token that starts linking a new identity to a signed-in user. The browser carries it
    # to the login route, which cannot get the Bearer token.
    LINK = "link"
    # A short-lived token in the callback's redirect URL after a link. It carries the new identity. The
    # frontend confirms it with the Bearer token of the same user, so a link that another person started
    # cannot finish in this browser.
    LINK_CODE = "link_code"


class LinkCode(BaseModel):
    """The claims of a link code: the user who started the link, and the identity to add."""

    user_id: uuid.UUID
    provider: OAuthProvider
    provider_subject: StrictStr
    email: EmailStr
    email_authoritative: StrictBool


def create_token(
    user_id: uuid.UUID,
    token_type: TokenType,
    expires_delta: timedelta,
    extra_claims: Mapping[str, Any] | None = None,
) -> str:
    """Create a signed token for a user.

    Args:
        user_id: The user the token is for.
        token_type: The kind of token.
        expires_delta: How long the token is valid for.
        extra_claims: More claims to sign. They cannot replace the standard ones.

    Returns:
        The encoded token.
    """
    now = datetime.now(UTC)
    claims = {
        **(extra_claims or {}),
        "sub": str(user_id),
        "type": token_type.value,
        "iat": now,
        "exp": now + expires_delta,
    }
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


def create_link_token(user_id: uuid.UUID) -> str:
    """Create a link token, valid for LINK_EXPIRE_SECONDS.

    Args:
        user_id: The signed-in user who starts the link.

    Returns:
        The encoded token.
    """
    return create_token(user_id, TokenType.LINK, timedelta(seconds=settings.LINK_EXPIRE_SECONDS))


def create_link_code(user_id: uuid.UUID, provider: OAuthProvider, info: OAuthUserInfo) -> str:
    """Create a link code, valid for LINK_EXPIRE_SECONDS.

    Args:
        user_id: The user who started the link.
        provider: The provider of the new identity.
        info: The verified profile of the new identity.

    Returns:
        The encoded code.
    """
    identity = {
        "provider": provider.value,
        "provider_subject": info.subject,
        "email": info.email,
        "email_authoritative": info.email_authoritative,
    }
    return create_token(user_id, TokenType.LINK_CODE, timedelta(seconds=settings.LINK_EXPIRE_SECONDS), identity)


def decode_link_code(code: str) -> LinkCode:
    """Check a link code and read the user and the identity from it.

    Args:
        code: The encoded code.

    Returns:
        The user who started the link, and the identity to add.

    Raises:
        AuthenticationError: If the code is not a valid link code, or an identity claim is missing or not
            valid. The error does not say which.
    """
    claims = _decode_claims(code, TokenType.LINK_CODE)
    try:
        return LinkCode.model_validate({**claims, "user_id": claims["sub"]})
    except ValueError as exc:  # pydantic's ValidationError is a ValueError
        raise AuthenticationError from exc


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
    claims = _decode_claims(token, expected_type)
    try:
        return uuid.UUID(claims["sub"])
    except ValueError as exc:
        raise AuthenticationError from exc


def _decode_claims(token: str, expected_type: TokenType) -> dict[str, Any]:
    """Check a token's signature, expiry, required claims and type.

    Args:
        token: The encoded token.
        expected_type: The kind of token the caller accepts.

    Returns:
        The token's claims.

    Raises:
        AuthenticationError: If any check fails. The error does not say which.
    """
    try:
        claims: dict[str, Any] = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[ALGORITHM], options={"require": REQUIRED_CLAIMS}
        )
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError from exc
    if claims["type"] != expected_type.value:
        raise AuthenticationError
    return claims
