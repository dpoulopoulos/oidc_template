from collections.abc import Generator
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlmodel import Session

from app.core.db import engine
from app.exceptions import AuthenticationError, NotFoundError, PermissionDeniedError
from app.models import OAuthProvider, User
from app.providers import OAuthClient, OAuthRegistry, oauth_registry
from app.services import AuthService, UserService


def get_db() -> Generator[Session]:
    """Give a request its own database session, closed when the request ends.

    Yields:
        A database session.
    """
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_db)]


def get_oauth_registry() -> OAuthRegistry:
    """Give the registry of the configured providers. Tests override it with a fake provider.

    Returns:
        The OAuth registry.
    """
    return oauth_registry


OAuthRegistryDep = Annotated[OAuthRegistry, Depends(get_oauth_registry)]


def get_oauth_client(provider: str, registry: OAuthRegistryDep) -> OAuthClient:
    """Give the client of the provider in the path.

    The path takes any string, so an unknown provider is a 404 like a provider that is not configured.

    Args:
        provider: The provider name from the path, for example "google".
        registry: The OAuth registry.

    Returns:
        The provider's client.

    Raises:
        NotFoundError: If the provider is unknown or not configured.
    """
    try:
        oauth_provider = OAuthProvider(provider)
    except ValueError as exc:
        raise NotFoundError("OAuth provider", provider) from exc
    return registry.get(oauth_provider)


OAuthClientDep = Annotated[OAuthClient, Depends(get_oauth_client)]


def get_auth_service(session: SessionDep) -> AuthService:
    """Give an auth service on the request's database session.

    Args:
        session: The request's database session.

    Returns:
        An auth service.
    """
    return AuthService(session)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_user_service(session: SessionDep) -> UserService:
    """Give a users service on the request's database session.

    Args:
        session: The request's database session.

    Returns:
        A users service.
    """
    return UserService(session)


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


# auto_error=False lets get_current_user refuse a missing or non-Bearer header with the same 401 as a
# bad token.
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)], auth_service: AuthServiceDep
) -> User:
    """Give the user of the request's session token.

    Args:
        credentials: The Bearer token from the Authorization header, or None if there is none.
        auth_service: The auth service.

    Returns:
        The signed-in user.

    Raises:
        AuthenticationError: If the header is missing, the token is not a valid session token, or the user
            no longer exists or is inactive.
    """
    if credentials is None:
        raise AuthenticationError
    return auth_service.get_session_user(credentials.credentials)


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_current_superuser(user: CurrentUser) -> User:
    """Give the signed-in user, if they are a superuser.

    Args:
        user: The signed-in user.

    Returns:
        The user.

    Raises:
        PermissionDeniedError: If the user is not a superuser.
    """
    if not user.is_superuser:
        raise PermissionDeniedError
    return user


CurrentSuperuser = Annotated[User, Depends(get_current_superuser)]
