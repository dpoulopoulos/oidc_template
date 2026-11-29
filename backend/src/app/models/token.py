from sqlmodel import SQLModel


class LoginCodeExchange(SQLModel):
    """The login code that the frontend swaps for a session token."""

    code: str


class SessionToken(SQLModel):
    """A session token. The frontend sends it as a Bearer token on every request."""

    access_token: str
    token_type: str = "bearer"


class LinkStart(SQLModel):
    """Where the browser goes to link a new identity. The URL carries a short-lived link token."""

    url: str


class LinkCodeConfirm(SQLModel):
    """The link code that the frontend confirms with the Bearer token of the user who started the link."""

    code: str
