import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest

from app.core.config import settings
from app.core.security import (
    TokenType,
    create_link_code,
    create_link_token,
    create_login_code,
    create_session_token,
    create_token,
    decode_link_code,
    decode_token,
)
from app.exceptions import AuthenticationError
from app.models import OAuthProvider, OAuthUserInfo

MakeToken = Callable[..., str]
MakeLinkCode = Callable[..., str]
TokenLifetime = Callable[[str], timedelta]


class TestCreateToken:
    @pytest.mark.parametrize("token_type", list(TokenType))
    def test_round_trips_to_the_same_user_id(self, token_type: TokenType) -> None:
        user_id = uuid.uuid4()

        token = create_token(user_id, token_type, timedelta(minutes=1))

        assert decode_token(token, token_type) == user_id

    def test_session_token_lives_for_the_configured_hours(self, token_lifetime: TokenLifetime) -> None:
        token = create_session_token(uuid.uuid4())

        assert token_lifetime(token) == timedelta(hours=settings.SESSION_TOKEN_EXPIRE_HOURS)

    def test_login_code_lives_for_the_configured_seconds(self, token_lifetime: TokenLifetime) -> None:
        token = create_login_code(uuid.uuid4())

        assert token_lifetime(token) == timedelta(seconds=settings.LOGIN_CODE_EXPIRE_SECONDS)

    def test_link_token_lives_for_the_configured_seconds(self, token_lifetime: TokenLifetime) -> None:
        token = create_link_token(uuid.uuid4())

        assert decode_token(token, TokenType.LINK)
        assert token_lifetime(token) == timedelta(seconds=settings.LINK_EXPIRE_SECONDS)


class TestDecodeToken:
    def test_refuses_a_login_code_as_a_session_token(self) -> None:
        with pytest.raises(AuthenticationError):
            decode_token(create_login_code(uuid.uuid4()), TokenType.SESSION)

    def test_refuses_a_session_token_as_a_login_code(self) -> None:
        with pytest.raises(AuthenticationError):
            decode_token(create_session_token(uuid.uuid4()), TokenType.LOGIN_CODE)

    def test_refuses_an_expired_token(self) -> None:
        token = create_token(uuid.uuid4(), TokenType.SESSION, timedelta(seconds=-1))

        with pytest.raises(AuthenticationError):
            decode_token(token, TokenType.SESSION)

    def test_refuses_a_token_signed_with_another_key(self, make_token: MakeToken) -> None:
        with pytest.raises(AuthenticationError):
            decode_token(make_token(key="another-key-that-is-long-enough-for-hs256"), TokenType.SESSION)

    def test_refuses_an_unsigned_token(self, make_token: MakeToken) -> None:
        with pytest.raises(AuthenticationError):
            decode_token(make_token(key=None, algorithm="none"), TokenType.SESSION)

    @pytest.mark.parametrize("claim", ["sub", "type", "iat", "exp"])
    def test_refuses_a_token_without_a_required_claim(self, make_token: MakeToken, omit: object, claim: str) -> None:
        with pytest.raises(AuthenticationError):
            decode_token(make_token(**{claim: omit}), TokenType.SESSION)

    def test_refuses_a_subject_that_is_not_a_uuid(self, make_token: MakeToken) -> None:
        with pytest.raises(AuthenticationError):
            decode_token(make_token(sub="not-a-uuid"), TokenType.SESSION)

    def test_refuses_a_string_that_is_not_a_token(self) -> None:
        with pytest.raises(AuthenticationError):
            decode_token("not-a-token", TokenType.SESSION)

    def test_accepts_a_valid_hand_made_token(self, make_token: MakeToken) -> None:
        user_id = uuid.uuid4()

        assert decode_token(make_token(sub=str(user_id)), TokenType.SESSION) == user_id


class TestLinkCode:
    def test_round_trips_the_user_and_the_identity(self) -> None:
        user_id = uuid.uuid4()
        info = OAuthUserInfo(
            subject="google-subject-123", email="ada@example.com", email_verified=True, email_authoritative=True
        )

        link = decode_link_code(create_link_code(user_id, OAuthProvider.GOOGLE, info))

        assert link.user_id == user_id
        assert link.provider is OAuthProvider.GOOGLE
        assert link.provider_subject == "google-subject-123"
        assert link.email == "ada@example.com"
        assert link.email_authoritative is True

    def test_lives_for_the_configured_seconds(self, token_lifetime: TokenLifetime) -> None:
        info = OAuthUserInfo(subject="google-subject-123", email="ada@example.com", email_verified=True)

        code = create_link_code(uuid.uuid4(), OAuthProvider.GOOGLE, info)

        assert token_lifetime(code) == timedelta(seconds=settings.LINK_EXPIRE_SECONDS)

    def test_accepts_a_valid_hand_made_code(self, make_link_code: MakeLinkCode) -> None:
        assert decode_link_code(make_link_code()).provider_subject == "google-subject-123"

    @pytest.mark.parametrize("token_type", [TokenType.LINK, TokenType.LOGIN_CODE, TokenType.SESSION])
    def test_refuses_another_token_type(self, make_link_code: MakeLinkCode, token_type: TokenType) -> None:
        with pytest.raises(AuthenticationError):
            decode_link_code(make_link_code(type=token_type.value))

    @pytest.mark.parametrize("claim", ["provider", "provider_subject", "email", "email_authoritative"])
    def test_refuses_a_missing_identity_claim(self, make_link_code: MakeLinkCode, omit: object, claim: str) -> None:
        with pytest.raises(AuthenticationError):
            decode_link_code(make_link_code(**{claim: omit}))

    @pytest.mark.parametrize(
        "overrides",
        [
            pytest.param({"provider": "github"}, id="unknown-provider"),
            pytest.param({"email_authoritative": "yes"}, id="flag-not-a-boolean"),
            pytest.param({"provider_subject": 123}, id="subject-not-a-string"),
            pytest.param({"email": "not-an-email"}, id="bad-email"),
        ],
    )
    def test_refuses_a_bad_identity_claim(self, make_link_code: MakeLinkCode, overrides: dict[str, object]) -> None:
        with pytest.raises(AuthenticationError):
            decode_link_code(make_link_code(**overrides))

    def test_refuses_an_expired_code(self) -> None:
        code = create_token(uuid.uuid4(), TokenType.LINK_CODE, timedelta(seconds=-1))

        with pytest.raises(AuthenticationError):
            decode_link_code(code)
