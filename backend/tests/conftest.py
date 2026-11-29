import uuid
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx2
import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request, Response, status
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, make_url, text
from sqlmodel import Field, Session, SQLModel

from app.api.deps import CurrentSuperuser, CurrentUser, get_db, get_oauth_registry
from app.api.errors import BASE_EXCEPTION_MAPPINGS, ExceptionMapping, register_exception_handlers
from app.api.session import add_session_middleware
from app.core.config import Settings, settings
from app.core.security import ALGORITHM, TokenType, create_session_token
from app.exceptions import NotFoundError, ServiceError
from app.main import app
from app.models import Identity, OAuthProvider, OAuthUserInfo, User
from app.models.mixins import CreatedAtMixin, PrimaryKeyMixin, UpdatedAtMixin
from app.providers import OAuthClient, OAuthRegistry
from app.providers.google import GOOGLE_METADATA_URL
from app.repositories import BaseRepository, IdentityRepository, UserRepository
from app.services import AuthService, UserService

ALEMBIC_INI = Path(__file__).parents[1] / "alembic.ini"

# Each test run gets its own database, with a short name that is unique per run. It does not derive
# from POSTGRES_DB, so it can never match, or be truncated into, the database from .env. Concurrent
# runs on the same server use different names and cannot drop each other's database.
TEST_DATABASE_NAME = f"pytest_{uuid.uuid4().hex[:12]}"
# Every Postgres server has this database. It is used to create and drop the test database.
MAINTENANCE_DATABASE_NAME = "postgres"


def database_url(database: str) -> str:
    """Build a URL to another database on the server configured in .env.

    Args:
        database: The database name.

    Returns:
        The URL, with the password included.
    """
    url = make_url(str(settings.SQLALCHEMY_DATABASE_URI)).set(database=database)
    return url.render_as_string(hide_password=False)


def create_database(maintenance_engine: Engine, database: str) -> None:
    """Create an empty database. Never drops one first: if the name is taken, this fails.

    Args:
        maintenance_engine: An AUTOCOMMIT engine: Postgres cannot create a database inside a transaction.
        database: The database name.
    """
    with maintenance_engine.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{database}"'))


def run_migrations(engine: Engine) -> None:
    """Apply every migration to the database behind the engine.

    Args:
        engine: The engine of the database to migrate.
    """
    config = Config(str(ALEMBIC_INI))
    with engine.begin() as connection:
        # env.py uses this connection instead of the database URL from the settings.
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


@pytest.fixture(scope="session")
def db_engine() -> Generator[Engine]:
    """Create a test database with every migration applied, and drop it at the end of the session.

    The schema comes from the migrations, not from the models, so the tests also run against
    what production gets.

    The database is dropped only after this run created it, so a run never deletes a database it does
    not own.

    Yields:
        An engine connected to the test database.
    """
    maintenance_engine = create_engine(database_url(MAINTENANCE_DATABASE_NAME), isolation_level="AUTOCOMMIT")
    create_database(maintenance_engine, TEST_DATABASE_NAME)
    engine = create_engine(database_url(TEST_DATABASE_NAME))
    try:
        run_migrations(engine)
        yield engine
    finally:
        engine.dispose()
        with maintenance_engine.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DATABASE_NAME}" WITH (FORCE)'))
        maintenance_engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Generator[Session]:
    """Give a test a session inside a transaction that is rolled back when the test ends.

    The session joins the outer transaction through a savepoint, so a commit() in the code under test
    only releases that savepoint. Nothing a test writes is ever visible to another test.

    Args:
        db_engine: The test database engine.

    Yields:
        A database session.
    """
    with db_engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            transaction.rollback()


@pytest.fixture
def base_settings_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set every required setting to a safe value.

    Tests that build a Settings object override single values on top of this.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    env = {
        "PROJECT_NAME": "Test Project",
        "PROJECT_ID": "test-project",
        "ENVIRONMENT": "local",
        "SECRET_KEY": "a-secure-secret-key",
        "POSTGRES_SERVER": "localhost",
        "POSTGRES_PORT": "5432",
        "POSTGRES_USER": "test_user",
        "POSTGRES_PASSWORD": "a-secure-password",
        "POSTGRES_DB": "test_db",
        "FIRST_SUPERUSER": "admin@example.com",
        "GOOGLE_CLIENT_ID": "",
        "GOOGLE_CLIENT_SECRET": "",
        "BACKEND_CORS_ORIGINS": "",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)


@pytest.fixture
def make_settings(base_settings_env: None) -> Callable[..., Settings]:  # noqa: ARG001 (requested for its side effect)
    """Build Settings from the environment only, ignoring any .env file.

    The required values come from base_settings_env. A test overrides single values with
    monkeypatch before it calls the factory, or passes them to the factory as keyword arguments,
    which go to the Settings constructor.

    Args:
        base_settings_env: Sets every required setting.

    Returns:
        A factory that reads the environment each time it is called.
    """

    def factory(**overrides: Any) -> Settings:
        return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]

    return factory


@pytest.fixture
def client() -> Generator[TestClient]:
    """Give a test client for the application, with its startup and shutdown events run.

    Yields:
        A test client.
    """
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def make_session_client() -> Callable[[Settings], TestClient]:
    """Build a throwaway app with the session middleware and one route, GET /write, that writes to the session.

    Returns:
        A factory that takes the settings for the middleware, and returns a test client.
    """

    def factory(app_settings: Settings) -> TestClient:
        session_app = FastAPI()
        add_session_middleware(session_app, app_settings)

        @session_app.get("/write")
        def write(request: Request) -> None:
            request.session["key"] = "value"

        return TestClient(session_app)

    return factory


class WidgetNotFoundError(NotFoundError):
    """A NotFoundError subclass, to test how handlers pick a mapping for subclasses."""

    def __init__(self) -> None:
        super().__init__("Widget")


@pytest.fixture
def widget_not_found_error() -> NotFoundError:
    """Create an error whose class is a subclass of NotFoundError.

    Returns:
        A WidgetNotFoundError.
    """
    return WidgetNotFoundError()


@pytest.fixture
def make_error_client() -> Callable[..., TestClient]:
    """Build a throwaway app with one route, GET /boom, that raises a given error.

    Returns:
        A factory that takes the error and any extra exception mappings, and returns a test client.
        The client returns server errors as 500 responses instead of raising them.
    """

    def factory(error: ServiceError, *extra_mappings: ExceptionMapping) -> TestClient:
        error_app = FastAPI()
        register_exception_handlers(error_app, [BASE_EXCEPTION_MAPPINGS, *extra_mappings])

        @error_app.get("/boom")
        def boom() -> None:
            raise error

        return TestClient(error_app, raise_server_exceptions=False)

    return factory


@pytest.fixture
def make_route() -> Callable[[list[str]], APIRoute]:
    """Build an API route named get_thing with the given tags.

    Returns:
        A factory that takes the tags and returns the route.
    """

    def factory(tags: list[str]) -> APIRoute:
        def get_thing() -> None:
            return None

        return APIRoute("/thing", get_thing, tags=list(tags))

    return factory


class Widget(SQLModel, PrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, table=True):
    """A table that exists only in the tests, to test the generic repository and the mixins."""

    __tablename__ = "test_widget"

    name: str = Field(default="")


@pytest.fixture
def widget_model() -> type[Widget]:
    """Give the test-only Widget table model.

    Returns:
        The Widget class.
    """
    return Widget


@pytest.fixture
def repository(db_session: Session, widget_model: type[Widget]) -> BaseRepository[Widget]:
    """Create the test_widget table and a repository for it.

    The table is created on the outer connection, not in the session's savepoint, so a rollback()
    inside a test keeps it. Postgres DDL is transactional, so the table disappears with the final
    rollback when the test ends.

    Args:
        db_session: The test's database session.
        widget_model: The Widget table model.

    Returns:
        A repository for the Widget table.
    """
    widget_model.__table__.create(db_session.get_bind())  # type: ignore[attr-defined]
    return BaseRepository(session=db_session, model_class=widget_model)


@pytest.fixture
def make_user(db_session: Session) -> Callable[..., User]:
    """Build users and write them to the test database.

    Args:
        db_session: The test's database session.

    Returns:
        A factory that takes User fields as keyword arguments, and returns the flushed user.
        Every user gets a unique email unless the test gives one.
    """

    def factory(**fields: Any) -> User:
        fields.setdefault("email", f"user-{uuid.uuid4().hex[:12]}@example.com")
        user = User(**fields)
        db_session.add(user)
        db_session.flush()
        db_session.refresh(user)
        return user

    return factory


@pytest.fixture
def make_identity(db_session: Session, make_user: Callable[..., User]) -> Callable[..., Identity]:
    """Build identities and write them to the test database.

    Args:
        db_session: The test's database session.
        make_user: Builds the owner when the test does not give one.

    Returns:
        A factory that takes Identity fields as keyword arguments, and returns the flushed identity.
        It links the identity to a new user unless the test gives a `user`, and gives it a unique
        subject unless the test gives a `provider_subject`.
    """

    def factory(user: User | None = None, **fields: Any) -> Identity:
        owner = user if user is not None else make_user()
        fields.setdefault("provider", OAuthProvider.GOOGLE)
        fields.setdefault("provider_subject", f"subject-{uuid.uuid4().hex}")
        fields.setdefault("email", owner.email)
        identity = Identity(user_id=owner.id, **fields)
        db_session.add(identity)
        db_session.flush()
        db_session.refresh(identity)
        return identity

    return factory


@pytest.fixture
def user_repository(db_session: Session) -> UserRepository:
    """Create a user repository on the test's database session.

    Args:
        db_session: The test's database session.

    Returns:
        A user repository.
    """
    return UserRepository(db_session)


@pytest.fixture
def identity_repository(db_session: Session) -> IdentityRepository:
    """Create an identity repository on the test's database session.

    Args:
        db_session: The test's database session.

    Returns:
        An identity repository.
    """
    return IdentityRepository(db_session)


@pytest.fixture
def auth_service(db_session: Session) -> AuthService:
    """Create an auth service on the test's database session.

    Args:
        db_session: The test's database session.

    Returns:
        An auth service.
    """
    return AuthService(db_session)


@pytest.fixture
def user_service(db_session: Session) -> UserService:
    """Create a users service on the test's database session.

    Args:
        db_session: The test's database session.

    Returns:
        A users service.
    """
    return UserService(db_session)


@pytest.fixture
def make_user_info() -> Callable[..., OAuthUserInfo]:
    """Build the profile that a provider returns after a sign-in.

    Returns:
        A factory that takes OAuthUserInfo fields as keyword arguments. By default the profile has a
        unique subject and email, and the provider is authoritative for the verified email.
    """

    def factory(**fields: Any) -> OAuthUserInfo:
        fields.setdefault("subject", f"subject-{uuid.uuid4().hex}")
        fields.setdefault("email", f"user-{uuid.uuid4().hex[:12]}@example.com")
        fields.setdefault("email_verified", True)
        fields.setdefault("email_authoritative", True)
        return OAuthUserInfo(**fields)

    return factory


# Marks a claim that make_token leaves out of the token.
OMIT = object()


@pytest.fixture
def make_token() -> Callable[..., str]:
    """Build tokens by hand, to test how decode_token treats tokens that create_token never makes.

    Returns:
        A factory that takes claim overrides as keyword arguments, and an optional `key` and
        `algorithm`. By default it builds a valid session token for a new user ID, signed like
        create_token signs it. A claim set to OMIT is left out.
    """

    def factory(key: str | None = settings.SECRET_KEY, algorithm: str = ALGORITHM, **overrides: Any) -> str:
        now = datetime.now(UTC)
        claims: dict[str, Any] = {
            "sub": str(uuid.uuid4()),
            "type": TokenType.SESSION.value,
            "iat": now,
            "exp": now + timedelta(hours=1),
        }
        claims.update(overrides)
        claims = {name: value for name, value in claims.items() if value is not OMIT}
        return jwt.encode(claims, key, algorithm=algorithm)

    return factory


@pytest.fixture
def make_link_code(make_token: Callable[..., str]) -> Callable[..., str]:
    """Build link codes by hand, to test how decode_link_code treats codes that create_link_code never makes.

    Args:
        make_token: Builds tokens by hand.

    Returns:
        A factory that takes claim overrides as keyword arguments. By default it builds a valid link
        code for a new user ID and a Google identity. A claim set to OMIT is left out.
    """

    def factory(**overrides: Any) -> str:
        claims: dict[str, Any] = {
            "type": TokenType.LINK_CODE.value,
            "provider": OAuthProvider.GOOGLE.value,
            "provider_subject": "google-subject-123",
            "email": "ada@example.com",
            "email_authoritative": True,
        }
        claims.update(overrides)
        return make_token(**claims)

    return factory


@pytest.fixture
def omit() -> object:
    """Give the marker that tells make_token to leave a claim out.

    Returns:
        The OMIT marker.
    """
    return OMIT


@pytest.fixture
def token_lifetime() -> Callable[[str], timedelta]:
    """Read how long a token is valid for.

    Returns:
        A function that takes a token signed with SECRET_KEY, and returns the time between its
        `iat` and `exp` claims.
    """

    def read(token: str) -> timedelta:
        claims = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        return timedelta(seconds=claims["exp"] - claims["iat"])

    return read


# Fake values for Google's OIDC endpoints. The URLs only need to match what the fake metadata says.
GOOGLE_ISSUER = "https://accounts.google.com"
GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_CLIENT_ID = "test-client-id.apps.googleusercontent.com"
GOOGLE_KEY_ID = "test-key"
# The redirect URI that the throwaway Google app below gives to Google.
GOOGLE_CALLBACK_URL = "http://testserver/callback"


class FakeGoogle:
    """Google's OIDC endpoints, faked behind an HTTP transport, so the tests never call Google.

    The metadata and the JWKS answer every request. The token endpoint answers with an error until a
    test sets an answer, because the ID token in it must carry the nonce of the test's own login. Any
    other request fails the test.
    """

    def __init__(self, signing_key: rsa.RSAPrivateKey) -> None:
        """Initialize a FakeGoogle.

        Args:
            signing_key: The key that signs the ID tokens. Its public part is in the JWKS.
        """
        self.signing_key = signing_key
        public_jwk = jwt.algorithms.RSAAlgorithm.to_jwk(signing_key.public_key(), as_dict=True)
        self.jwks = {"keys": [{**public_jwk, "kid": GOOGLE_KEY_ID, "alg": "RS256"}]}
        self.token_response = httpx2.Response(status.HTTP_503_SERVICE_UNAVAILABLE)
        self.token_requests: list[httpx2.Request] = []
        self.transport = httpx2.MockTransport(self.handle)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        """Answer one request that Authlib sends to Google.

        Args:
            request: The request.

        Returns:
            The fake answer.

        Raises:
            AssertionError: If the request is not one that Google answers.
        """
        endpoint = (request.method, str(request.url))
        if endpoint == ("GET", GOOGLE_METADATA_URL):
            return httpx2.Response(
                status.HTTP_200_OK,
                json={
                    "issuer": GOOGLE_ISSUER,
                    "authorization_endpoint": GOOGLE_AUTHORIZE_URL,
                    "token_endpoint": GOOGLE_TOKEN_URL,
                    "jwks_uri": GOOGLE_JWKS_URL,
                    "id_token_signing_alg_values_supported": ["RS256"],
                },
            )
        if endpoint == ("GET", GOOGLE_JWKS_URL):
            return httpx2.Response(status.HTTP_200_OK, json=self.jwks)
        if endpoint == ("POST", GOOGLE_TOKEN_URL):
            self.token_requests.append(request)
            return self.token_response
        raise AssertionError(f"Unexpected request to Google: {request.method} {request.url}")

    def id_token(self, login_nonce: str, key: rsa.RSAPrivateKey | None = None, **overrides: Any) -> str:
        """Build an ID token like Google's.

        Args:
            login_nonce: The nonce from the login redirect. It goes in the `nonce` claim, unless an
                override changes that claim.
            key: The signing key. The default is the key in the JWKS.
            **overrides: Claim overrides. A claim set to OMIT is left out.

        Returns:
            The signed ID token.
        """
        now = datetime.now(UTC)
        claims: dict[str, Any] = {
            "iss": GOOGLE_ISSUER,
            "aud": GOOGLE_CLIENT_ID,
            "sub": "google-subject-123",
            "email": "ada@example.com",
            "email_verified": True,
            "name": "Ada Lovelace",
            "picture": "https://example.com/ada.png",
            "nonce": login_nonce,
            "iat": now,
            "exp": now + timedelta(hours=1),
        }
        claims.update(overrides)
        claims = {name: value for name, value in claims.items() if value is not OMIT}
        signing_key = key if key is not None else self.signing_key
        return jwt.encode(claims, signing_key, algorithm="RS256", headers={"kid": GOOGLE_KEY_ID})

    def respond_with_id_token(self, login_nonce: str, key: rsa.RSAPrivateKey | None = None, **overrides: Any) -> None:
        """Make the token endpoint return an access token and an ID token.

        Args:
            login_nonce: The nonce from the login redirect.
            key: The signing key. The default is the key in the JWKS.
            **overrides: Claim overrides for the ID token. A claim set to OMIT is left out.
        """
        self.respond(
            status.HTTP_200_OK,
            {
                "access_token": "test-access-token",
                "token_type": "Bearer",
                "expires_in": 3600,
                "id_token": self.id_token(login_nonce, key, **overrides),
            },
        )

    def respond(self, status_code: int, body: dict[str, Any]) -> None:
        """Make the token endpoint return any JSON answer.

        Args:
            status_code: The HTTP status code.
            body: The JSON body.
        """
        self.token_response = httpx2.Response(status_code, json=body)


@pytest.fixture(scope="session")
def rsa_key() -> rsa.RSAPrivateKey:
    """Create an RSA key once per run. Making one takes time.

    Returns:
        A 2048-bit RSA private key.
    """
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def other_rsa_key() -> rsa.RSAPrivateKey:
    """Create an RSA key that is not in the fake JWKS.

    Returns:
        A 2048-bit RSA private key.
    """
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def fake_google(rsa_key: rsa.RSAPrivateKey) -> FakeGoogle:
    """Fake Google's OIDC endpoints.

    Args:
        rsa_key: The key that signs the ID tokens.

    Returns:
        The fake Google.
    """
    return FakeGoogle(rsa_key)


@pytest.fixture
def google_settings(make_settings: Callable[..., Settings]) -> Settings:
    """Build settings with Google sign-in turned on.

    Args:
        make_settings: Builds settings from the environment.

    Returns:
        The settings.
    """
    return make_settings(GOOGLE_CLIENT_ID=GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET="test-client-secret")


@pytest.fixture
def google_client(google_settings: Settings, fake_google: FakeGoogle) -> OAuthClient:
    """Create the Google client from a registry with Google turned on. It talks to the fake Google.

    Args:
        google_settings: Settings with Google sign-in turned on.
        fake_google: The fake Google.

    Returns:
        The Google client.
    """
    return OAuthRegistry(google_settings, transport=fake_google.transport).get(OAuthProvider.GOOGLE)


@pytest.fixture
def google_app(google_settings: Settings, google_client: OAuthClient) -> TestClient:
    """Build a throwaway app that signs in with Google, to test the client without the real routes.

    GET /login redirects to Google. GET /callback finishes the sign-in and returns the user info.

    Args:
        google_settings: Settings with Google sign-in turned on.
        google_client: The Google client.

    Returns:
        A test client that does not follow redirects.
    """
    google_test_app = FastAPI()
    add_session_middleware(google_test_app, google_settings)
    register_exception_handlers(google_test_app, [BASE_EXCEPTION_MAPPINGS])

    @google_test_app.get("/login")
    async def login(request: Request) -> Response:
        return await google_client.authorize_redirect(request, GOOGLE_CALLBACK_URL)

    @google_test_app.get("/callback")
    async def callback(request: Request) -> OAuthUserInfo:
        return await google_client.fetch_user_info(request)

    return TestClient(google_test_app, follow_redirects=False)


@pytest.fixture
def start_google_login(google_app: TestClient) -> Callable[[], dict[str, str]]:
    """Start a sign-in on the throwaway Google app. The session cookie stays in the client.

    Args:
        google_app: The throwaway Google app.

    Returns:
        A function that calls GET /login and returns the query parameters of the redirect to Google.
    """

    def start() -> dict[str, str]:
        response = google_app.get("/login")
        return dict(parse_qsl(urlsplit(response.headers["location"]).query))

    return start


@pytest.fixture
def make_api_client(db_session: Session) -> Generator[Callable[[OAuthRegistry], TestClient]]:
    """Build test clients for the real app, on the test's database session and a given OAuth registry.

    The overrides are removed when the test ends.

    Args:
        db_session: The test's database session. Every request uses it.

    Yields:
        A factory that takes the OAuth registry, and returns a test client that does not follow redirects.
    """

    def factory(registry: OAuthRegistry) -> TestClient:
        app.dependency_overrides[get_db] = lambda: db_session
        app.dependency_overrides[get_oauth_registry] = lambda: registry
        return TestClient(app, follow_redirects=False)

    yield factory
    app.dependency_overrides.clear()


@pytest.fixture
def api_client(
    make_api_client: Callable[[OAuthRegistry], TestClient], google_settings: Settings, fake_google: FakeGoogle
) -> TestClient:
    """Build a test client for the real app, with Google turned on and faked.

    Args:
        make_api_client: Builds test clients for the real app.
        google_settings: Settings with Google sign-in turned on.
        fake_google: The fake Google.

    Returns:
        A test client that does not follow redirects.
    """
    return make_api_client(OAuthRegistry(google_settings, transport=fake_google.transport))


@pytest.fixture
def db_client(
    make_api_client: Callable[[OAuthRegistry], TestClient], make_settings: Callable[..., Settings]
) -> TestClient:
    """Build a test client for the real app on the test's database session, with no provider set up.

    Args:
        make_api_client: Builds test clients for the real app.
        make_settings: Builds settings from the environment.

    Returns:
        A test client that does not follow redirects.
    """
    return make_api_client(OAuthRegistry(make_settings()))


@pytest.fixture
def start_api_login(api_client: TestClient) -> Callable[[], dict[str, str]]:
    """Start a Google sign-in on the real app. The session cookie stays in the client.

    Args:
        api_client: The test client for the real app.

    Returns:
        A function that calls the login route and returns the query parameters of the redirect to Google.
    """

    def start() -> dict[str, str]:
        response = api_client.get(f"{settings.API_V1_STR}/auth/login/google")
        return dict(parse_qsl(urlsplit(response.headers["location"]).query))

    return start


@pytest.fixture
def make_auth_headers() -> Callable[[User], dict[str, str]]:
    """Build the Authorization header that signs a user in.

    Returns:
        A function that takes a user, and returns the header with a new session token.
    """

    def build(user: User) -> dict[str, str]:
        return {"Authorization": f"Bearer {create_session_token(user.id)}"}

    return build


@pytest.fixture
def protected_client(db_session: Session) -> TestClient:
    """Build a throwaway app with one route per current-user dependency, on the test's database session.

    GET /me needs a signed-in user, and GET /admin needs a superuser. Both return the user's ID.

    Args:
        db_session: The test's database session.

    Returns:
        A test client.
    """
    protected_app = FastAPI()
    register_exception_handlers(protected_app, [BASE_EXCEPTION_MAPPINGS])
    protected_app.dependency_overrides[get_db] = lambda: db_session

    @protected_app.get("/me")
    def me(user: CurrentUser) -> uuid.UUID:
        return user.id

    @protected_app.get("/admin")
    def admin(user: CurrentSuperuser) -> uuid.UUID:
        return user.id

    return TestClient(protected_app)


@pytest.fixture
def link_through_google(
    api_client: TestClient, fake_google: FakeGoogle, make_auth_headers: Callable[[User], dict[str, str]]
) -> Callable[..., TestClient]:
    """Run the link flow on the real app up to the callback, as the frontend and the browser would.

    Args:
        api_client: The test client for the real app. It plays the browser, and keeps the session cookie.
        fake_google: The fake Google.
        make_auth_headers: Builds the Authorization header for a user.

    Returns:
        A function that takes the user who starts the link and any ID token claim overrides, and returns
        the callback's response.
    """

    def run(user: User, **id_token_overrides: Any) -> Any:
        start = api_client.post(f"{settings.API_V1_STR}/auth/link/google", headers=make_auth_headers(user))
        # The URL is on BACKEND_HOST. Open only its path, so the session cookie stays on the test host.
        link_url = urlsplit(start.json()["url"])
        to_google = api_client.get(f"{link_url.path}?{link_url.query}")
        params = dict(parse_qsl(urlsplit(to_google.headers["location"]).query))
        fake_google.respond_with_id_token(params["nonce"], **id_token_overrides)
        return api_client.get(
            f"{settings.API_V1_STR}/auth/callback/google", params={"code": "test-code", "state": params["state"]}
        )

    return run


@pytest.fixture
def read_fragment() -> Callable[[Any], dict[str, str]]:
    """Read the fragment parameters of a redirect to the frontend.

    Returns:
        A function that takes a redirect response, and returns the parameters after the "#".
    """

    def read(response: Any) -> dict[str, str]:
        return dict(parse_qsl(urlsplit(response.headers["location"]).fragment))

    return read
