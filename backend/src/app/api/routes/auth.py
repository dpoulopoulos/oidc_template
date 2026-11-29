from urllib.parse import urlencode

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import RedirectResponse

from app.api.deps import AuthServiceDep, OAuthClientDep
from app.core.config import settings
from app.core.security import create_login_code
from app.exceptions import AuthenticationError
from app.models import LoginCodeExchange, SessionToken

router = APIRouter(prefix="/auth", tags=["auth"])

# The error that the frontend gets when a sign-in fails. It does not say why.
LOGIN_FAILED = "login_failed"


def frontend_callback_url(**params: str) -> str:
    """Build the URL of the frontend page that finishes a sign-in.

    The parameters go in the fragment, not the query string. Browsers never send the fragment to a
    server, so the login code stays out of server and proxy logs.

    Args:
        **params: The fragment parameters, for example code="...".

    Returns:
        The URL. It is always on FRONTEND_HOST, so the redirect cannot be sent anywhere else.
    """
    return f"{settings.FRONTEND_HOST.rstrip('/')}{settings.FRONTEND_AUTH_CALLBACK_PATH}#{urlencode(params)}"


@router.get("/login/{provider}")
async def login(request: Request, client: OAuthClientDep) -> RedirectResponse:
    """Send the user to the provider's sign-in page.

    The redirect URI is built from BACKEND_HOST, not from the request: the Host header comes from the
    client, and it can be wrong behind a proxy.
    """
    callback_path = request.app.url_path_for("callback", provider=client.provider.value)
    return await client.authorize_redirect(request, f"{settings.BACKEND_HOST.rstrip('/')}{callback_path}")


@router.get("/callback/{provider}")
async def callback(request: Request, client: OAuthClientDep, auth_service: AuthServiceDep) -> RedirectResponse:
    """Finish the sign-in, and send the user to the frontend with a login code.

    The user is in a browser, so a failure also redirects to the frontend, with an error instead of a code.
    """
    try:
        info = await client.fetch_user_info(request)
        # The database calls block, so they run in a worker thread, not on the event loop.
        user = await run_in_threadpool(auth_service.sign_in, client.provider, info)
    except AuthenticationError:
        return RedirectResponse(frontend_callback_url(error=LOGIN_FAILED), status_code=302)
    return RedirectResponse(frontend_callback_url(code=create_login_code(user.id)), status_code=302)


@router.post("/token")
def token(body: LoginCodeExchange, auth_service: AuthServiceDep) -> SessionToken:
    """Swap the login code from the callback for a session token."""
    return SessionToken(access_token=auth_service.exchange_login_code(body.code))
