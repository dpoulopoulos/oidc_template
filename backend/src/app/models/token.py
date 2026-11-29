from sqlmodel import SQLModel


class LoginCodeExchange(SQLModel):
    """The login code that the frontend swaps for a session token."""

    code: str


class SessionToken(SQLModel):
    """A session token. The frontend sends it as a Bearer token on every request."""

    access_token: str
    token_type: str = "bearer"
