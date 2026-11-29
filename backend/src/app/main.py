from fastapi import FastAPI
from fastapi.routing import APIRoute
from starlette.middleware.cors import CORSMiddleware

from app.api.errors import BASE_EXCEPTION_MAPPINGS, register_exception_handlers
from app.api.main import api_router
from app.api.session import add_session_middleware
from app.core.config import settings


def custom_generate_unique_id(route: APIRoute) -> str:
    """Build an operation ID from the route's first tag and its name.

    Generated API clients use this ID as the function name, for example "users-get_user_me".

    Args:
        route: The API route.

    Returns:
        "<tag>-<name>", or the route name alone when the route has no tags.
    """
    return f"{route.tags[0]}-{route.name}" if route.tags else route.name


app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    generate_unique_id_function=custom_generate_unique_id,
)

if settings.all_cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.all_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

add_session_middleware(app, settings)

app.include_router(api_router, prefix=settings.API_V1_STR)

register_exception_handlers(app, [BASE_EXCEPTION_MAPPINGS])
