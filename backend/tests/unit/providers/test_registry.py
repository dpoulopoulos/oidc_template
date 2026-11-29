from collections.abc import Callable

import pytest

from app.core.config import Settings
from app.exceptions import NotFoundError
from app.models import OAuthProvider
from app.providers import OAuthRegistry
from app.providers.google import GoogleClient

MakeSettings = Callable[..., Settings]


def test_registers_google_when_it_is_configured(google_settings: Settings) -> None:
    assert isinstance(OAuthRegistry(google_settings).get(OAuthProvider.GOOGLE), GoogleClient)


def test_refuses_a_provider_that_is_not_configured(make_settings: MakeSettings) -> None:
    with pytest.raises(NotFoundError):
        OAuthRegistry(make_settings()).get(OAuthProvider.GOOGLE)
