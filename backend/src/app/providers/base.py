from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any, ClassVar, Self

import httpx2
from authlib.common.errors import AuthlibBaseError
from authlib.integrations.starlette_client import OAuth, StarletteOAuth2App
from joserfc.errors import JoseError
from starlette.requests import Request
from starlette.responses import RedirectResponse

from app.core.config import Settings
from app.exceptions import AuthenticationError
from app.models import OAuthProvider, OAuthUserInfo

# Everything that can go wrong in a callback: a bad or reused `state` and an error from the provider
# (AuthlibBaseError), a bad ID token (JoseError, and ValueError from Authlib's claim checks), a failed
# call to the provider (httpx2.HTTPError), and claims that do not fit OAuthUserInfo (pydantic's
# ValidationError is a ValueError).
CALLBACK_ERRORS = (AuthlibBaseError, JoseError, httpx2.HTTPError, ValueError)


class OAuthClient(ABC):
    """One provider's sign-in. Authlib does the OAuth steps, and the subclass maps the profile.

    Authlib creates the `state`, the PKCE verifier and the `nonce`, keeps them in the session cookie,
    and checks them in the callback. It also checks the ID token's signature, expiry and nonce, and the
    issuer and audience that _claims_options asks for.

    Authlib does not check how old the stored `state` is. The session cookie's max_age does that: the
    signed cookie expires after OAUTH_STATE_EXPIRE_MINUTES.
    """

    provider: ClassVar[OAuthProvider]

    def __init__(self, app: StarletteOAuth2App) -> None:
        """Initialize an OAuthClient.

        Args:
            app: The Authlib client registered for the provider.
        """
        self._app = app

    @classmethod
    @abstractmethod
    def register(cls, oauth: OAuth, settings: Settings, transport: httpx2.AsyncBaseTransport | None) -> Self | None:
        """Register the provider with Authlib.

        Args:
            oauth: The Authlib registry.
            settings: The settings with the provider's credentials.
            transport: The transport for every call to the provider, or None for the network.

        Returns:
            The client, or None if the provider is not configured.
        """

    @staticmethod
    @abstractmethod
    def map_claims(claims: Mapping[str, Any]) -> OAuthUserInfo:
        """Map the provider's verified ID token claims to the common profile.

        Args:
            claims: The ID token claims.

        Returns:
            The profile.

        Raises:
            pydantic.ValidationError: If a required claim is missing or a value is not valid.
        """

    async def authorize_redirect(self, request: Request, redirect_uri: str) -> RedirectResponse:
        """Send the user to the provider's sign-in page.

        Args:
            request: The request. Authlib writes the OAuth state to its session.
            redirect_uri: Where the provider sends the user back to. It must be registered at the provider.

        Returns:
            A redirect to the provider.
        """
        response: RedirectResponse = await self._app.authorize_redirect(request, redirect_uri)
        return response

    async def _claims_options(self) -> dict[str, Any]:
        """Build the ID token checks that Authlib runs on top of the signature, expiry and nonce.

        Authlib checks only the issuer by default. It checks the audience only through `azp`, so a token
        for another client passes when its `azp` names this client. OIDC requires that `aud` contains
        this client's ID.

        Returns:
            The claims options: the issuer must be the one in the provider's metadata, and the audience
            must contain this client's ID.
        """
        metadata = await self._app.load_server_metadata()
        return {
            "iss": {"essential": True, "values": [metadata.get("issuer")]},
            "aud": {"essential": True, "values": [self._app.client_id]},
        }

    async def fetch_user_info(self, request: Request) -> OAuthUserInfo:
        """Finish the sign-in in the callback, and read the user's profile from the ID token.

        Args:
            request: The callback request, with the `code` and `state` query parameters.

        Returns:
            The user's profile.

        Raises:
            AuthenticationError: If any check fails. The error does not say which.
        """
        try:
            token = await self._app.authorize_access_token(request, claims_options=await self._claims_options())
            # Authlib only parses the ID token when the response has one.
            if "userinfo" not in token:
                raise AuthenticationError
            return self.map_claims(token["userinfo"])
        except CALLBACK_ERRORS as exc:
            raise AuthenticationError from exc
