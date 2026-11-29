import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest

from app.core.config import settings
from app.core.security import (
    TokenType,
    create_login_code,
    create_session_token,
    create_token,
    decode_token,
)
from app.exceptions import AuthenticationError

MakeToken = Callable[..., str]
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
