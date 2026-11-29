from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from app.core.config import Settings

# The frontend uses Bearer tokens, so this cookie only carries the OAuth flow from the redirect to the
# callback.
SESSION_COOKIE = "oauth_session"


def add_session_middleware(app: FastAPI, settings: Settings) -> None:
    """Add the signed session cookie that Authlib uses to keep the OAuth state.

    Authlib keeps the `state`, the PKCE verifier and the `nonce` in this cookie between the redirect to
    the provider and the callback. The cookie is signed with SECRET_KEY, so a client cannot change it.

    The cookie is SameSite=Lax: the browser still sends it on the provider's top-level redirect back to
    the callback, but not on cross-site requests from other pages.

    Args:
        app: The application.
        settings: The settings. The cookie is Secure outside local, and it expires with the OAuth state.
    """
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.SECRET_KEY,
        session_cookie=SESSION_COOKIE,
        max_age=settings.OAUTH_STATE_EXPIRE_MINUTES * 60,
        same_site="lax",
        https_only=settings.ENVIRONMENT != "local",
    )
