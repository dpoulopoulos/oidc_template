import httpx2
from authlib.integrations.starlette_client import OAuth

from app.core.config import Settings, settings
from app.exceptions import NotFoundError
from app.models import OAuthProvider

from .base import OAuthClient
from .google import GoogleClient

# Every supported provider. A new provider is one new module and one new entry here.
PROVIDER_CLIENTS: tuple[type[OAuthClient], ...] = (GoogleClient,)


class OAuthRegistry:
    """The clients of the providers that are configured."""

    def __init__(self, settings: Settings, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        """Register every configured provider with a new Authlib registry.

        Args:
            settings: The settings with the providers' credentials.
            transport: The transport for every call to the providers. The default sends the calls over
                the network. Tests give a fake one.
        """
        oauth = OAuth()
        self._clients: dict[OAuthProvider, OAuthClient] = {}
        for client_cls in PROVIDER_CLIENTS:
            client = client_cls.register(oauth, settings, transport)
            if client is not None:
                self._clients[client_cls.provider] = client

    def get(self, provider: OAuthProvider) -> OAuthClient:
        """Get the client of a provider.

        Args:
            provider: The provider.

        Returns:
            The provider's client.

        Raises:
            NotFoundError: If the provider is not configured.
        """
        try:
            return self._clients[provider]
        except KeyError as exc:
            raise NotFoundError("OAuth provider", provider.value) from exc


oauth_registry = OAuthRegistry(settings)
