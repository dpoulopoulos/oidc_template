import uuid
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import RedirectResponse

from app.api.deps import AuthServiceDep, CurrentUser, OAuthClientDep
from app.core.config import settings
from app.core.security import TokenType, create_link_token, create_login_code, decode_token
from app.exceptions import AuthenticationError
from app.models import IdentityPublic, LinkCodeConfirm, LinkStart, LoginCodeExchange, SessionToken

router = APIRouter(prefix="/auth", tags=["auth"])

# The errors that the frontend gets when a sign-in or a link fails. They do not say why.
LOGIN_FAILED = "login_failed"
LINK_FAILED = "link_failed"
# The session cookie key that marks a flow as a link, with the ID of the user who started it.
LINK_USER_KEY = "link_user_id"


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


def backend_url(request: Request, route_name: str, **path_params: str) -> str:
    """Build the absolute URL of a backend route from BACKEND_HOST, not from the request.

    The Host header comes from the client, and it can be wrong behind a proxy.

    Args:
        request: The request, to find the route.
        route_name: The route's name.
        **path_params: The route's path parameters.

    Returns:
        The URL.
    """
    return f"{settings.BACKEND_HOST.rstrip('/')}{request.app.url_path_for(route_name, **path_params)}"


def redirect_to_frontend(**params: str) -> RedirectResponse:
    """Redirect the browser to the frontend page that finishes a sign-in or a link.

    Args:
        **params: The fragment parameters.

    Returns:
        The redirect.
    """
    return RedirectResponse(frontend_callback_url(**params), status_code=302)


@router.get("/login/{provider}")
async def login(request: Request, client: OAuthClientDep, link_token: str | None = None) -> RedirectResponse:
    """Send the user to the provider's sign-in page.

    With a link token, the flow links a new identity to the token's user instead of signing in. The
    user's ID goes in the signed session cookie, so the callback knows it.
    """
    if link_token is None:
        # A sign-in, even if this browser left a link unfinished.
        request.session.pop(LINK_USER_KEY, None)
    else:
        try:
            user_id = decode_token(link_token, TokenType.LINK)
        except AuthenticationError:
            return redirect_to_frontend(error=LINK_FAILED)
        request.session[LINK_USER_KEY] = str(user_id)
    return await client.authorize_redirect(request, backend_url(request, "callback", provider=client.provider.value))


@router.get("/callback/{provider}")
async def callback(request: Request, client: OAuthClientDep, auth_service: AuthServiceDep) -> RedirectResponse:
    """Finish the sign-in, and send the user to the frontend with a login code.

    For a link, send a link code instead, which the frontend confirms. The user is in a browser, so a
    failure also redirects to the frontend, with an error instead of a code.
    """
    link_user_id = request.session.pop(LINK_USER_KEY, None)
    if link_user_id is not None:
        try:
            info = await client.fetch_user_info(request)
            link_code = auth_service.issue_link_code(uuid.UUID(link_user_id), client.provider, info)
        except AuthenticationError:
            return redirect_to_frontend(error=LINK_FAILED)
        return redirect_to_frontend(link_code=link_code)

    try:
        info = await client.fetch_user_info(request)
        # The database calls block, so they run in a worker thread, not on the event loop.
        user = await run_in_threadpool(auth_service.sign_in, client.provider, info)
    except AuthenticationError:
        return redirect_to_frontend(error=LOGIN_FAILED)
    return redirect_to_frontend(code=create_login_code(user.id))


@router.post("/token")
def token(body: LoginCodeExchange, auth_service: AuthServiceDep) -> SessionToken:
    """Swap the login code from the callback for a session token."""
    return SessionToken(access_token=auth_service.exchange_login_code(body.code))


# Declared before /link/{provider}, which would match "confirm" as a provider.
@router.post("/link/confirm")
def confirm_link(body: LinkCodeConfirm, user: CurrentUser, auth_service: AuthServiceDep) -> IdentityPublic:
    """Add the identity in a link code to the signed-in user, if that user started the link."""
    return IdentityPublic.model_validate(auth_service.confirm_link(user, body.code))


@router.post("/link/{provider}")
def start_link(request: Request, user: CurrentUser, client: OAuthClientDep) -> LinkStart:
    """Start linking a new identity to the signed-in user.

    A browser redirect cannot carry the Bearer token, so the frontend sends the browser to the returned
    URL instead. Its link token lives for LINK_EXPIRE_SECONDS.
    """
    login_url = backend_url(request, "login", provider=client.provider.value)
    return LinkStart(url=f"{login_url}?{urlencode({'link_token': create_link_token(user.id)})}")
