from collections.abc import Mapping
from typing import Any, Self

import httpx2
from authlib.integrations.starlette_client import OAuth

from app.core.config import Settings
from app.models import OAuthProvider, OAuthUserInfo

from .base import OAuthClient

# Authlib reads Google's endpoints and signing keys from this document.
GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"
GMAIL_SUFFIX = "@gmail.com"


class GoogleClient(OAuthClient):
    """Sign in with Google."""

    provider = OAuthProvider.GOOGLE

    @classmethod
    def register(cls, oauth: OAuth, settings: Settings, transport: httpx2.AsyncBaseTransport | None) -> Self | None:
        """Register Google with Authlib.

        Args:
            oauth: The Authlib registry.
            settings: The settings with the Google credentials.
            transport: The transport for every call to Google, or None for the network.

        Returns:
            The client, or None if Google is not configured.
        """
        if not settings.google_enabled:
            return None
        client_kwargs: dict[str, Any] = {"scope": "openid email profile", "code_challenge_method": "S256"}
        # Authlib gives these to every HTTP client it makes: for the metadata, the JWKS and the token.
        if transport is not None:
            client_kwargs["transport"] = transport
        app = oauth.register(
            name=cls.provider.value,
            client_id=settings.GOOGLE_CLIENT_ID,
            client_secret=settings.GOOGLE_CLIENT_SECRET,
            server_metadata_url=GOOGLE_METADATA_URL,
            client_kwargs=client_kwargs,
        )
        return cls(app)

    @staticmethod
    def map_claims(claims: Mapping[str, Any]) -> OAuthUserInfo:
        """Map Google's ID token claims to the common profile.

        Args:
            claims: The ID token claims.

        Returns:
            The profile. The name and the picture are None when Google does not send them.
        """
        info = OAuthUserInfo.model_validate(
            {
                "subject": claims.get("sub"),
                "email": claims.get("email"),
                "email_verified": claims.get("email_verified", False),
                "full_name": claims.get("name"),
                "avatar_url": claims.get("picture"),
            }
        )
        info.email_authoritative = info.email_verified and _google_owns_the_email(info.email, claims.get("hd"))
        return info


def _google_owns_the_email(email: str, hosted_domain: object) -> bool:
    """Tell whether Google is authoritative for an email: a Gmail address, or a Google Workspace account.

    See https://developers.google.com/identity/sign-in/web/backend-auth.

    Args:
        email: The `email` claim.
        hosted_domain: The `hd` claim. Google sets it only for Workspace accounts.

    Returns:
        True if Google owns the email's mailbox.
    """
    return email.lower().endswith(GMAIL_SUFFIX) or bool(hosted_domain)
