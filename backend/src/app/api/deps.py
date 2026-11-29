from collections.abc import Generator
from typing import Annotated

from fastapi import Depends
from sqlmodel import Session

from app.core.db import engine
from app.exceptions import NotFoundError
from app.models import OAuthProvider
from app.providers import OAuthClient, OAuthRegistry, oauth_registry
from app.services import AuthService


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
