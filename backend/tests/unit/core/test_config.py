from collections.abc import Callable

import pytest
from sqlalchemy import make_url

from app.core.config import DEFAULT_SECRET, Settings, parse_cors

MakeSettings = Callable[..., Settings]


class TestParseCors:
    def test_splits_a_comma_separated_string(self) -> None:
        assert parse_cors("http://a.com, http://b.com,") == ["http://a.com", "http://b.com"]

    def test_keeps_a_list(self) -> None:
        assert parse_cors(["http://a.com"]) == ["http://a.com"]

    def test_decodes_a_json_list_string(self) -> None:
        assert parse_cors('["http://a.com", "http://b.com"]') == ["http://a.com", "http://b.com"]

    def test_rejects_a_json_string_that_is_not_a_list(self) -> None:
        with pytest.raises(ValueError):
            parse_cors('["http://a.com"')

    def test_rejects_other_types(self) -> None:
        with pytest.raises(ValueError):
            parse_cors(42)


class TestSettings:
    def test_builds_the_database_uri(self, make_settings: MakeSettings) -> None:
        settings = make_settings()

        assert str(settings.SQLALCHEMY_DATABASE_URI) == (
            "postgresql+psycopg://test_user:a-secure-password@localhost:5432/test_db"
        )

    def test_adds_the_frontend_host_to_cors_origins(
        self, make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("BACKEND_CORS_ORIGINS", "http://localhost/,https://example.com")
        monkeypatch.setenv("FRONTEND_HOST", "http://localhost:5173")

        settings = make_settings()

        assert settings.all_cors_origins == ["http://localhost", "https://example.com", "http://localhost:5173"]

    def test_accepts_a_json_list_string_in_the_constructor(self, make_settings: MakeSettings) -> None:
        settings = make_settings(
            BACKEND_CORS_ORIGINS='["https://admin.example.com"]', FRONTEND_HOST="http://localhost:5173"
        )

        assert settings.all_cors_origins == ["https://admin.example.com", "http://localhost:5173"]

    def test_accepts_a_json_list_from_the_environment(
        self, make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("BACKEND_CORS_ORIGINS", '["https://admin.example.com"]')
        monkeypatch.setenv("FRONTEND_HOST", "http://localhost:5173")

        assert make_settings().all_cors_origins == ["https://admin.example.com", "http://localhost:5173"]

    def test_strips_the_trailing_slash_from_the_frontend_host(
        self, make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FRONTEND_HOST", "https://ui.example.com/")

        assert make_settings().all_cors_origins == ["https://ui.example.com"]

    def test_percent_encodes_database_credentials(
        self, make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("POSTGRES_USER", "app@user")
        monkeypatch.setenv("POSTGRES_PASSWORD", "p@ss/w:rd%#")

        url = make_url(str(make_settings().SQLALCHEMY_DATABASE_URI))

        assert url.username == "app@user"
        assert url.password == "p@ss/w:rd%#"
        assert url.host == "localhost"
        assert url.database == "test_db"

    @pytest.mark.parametrize("database", ["oauth?tenant=blue", "50%off", "a/b#c"])
    def test_percent_encodes_the_database_name(
        self, make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch, database: str
    ) -> None:
        monkeypatch.setenv("POSTGRES_DB", database)

        url = make_url(str(make_settings().SQLALCHEMY_DATABASE_URI))

        assert url.database == database
        assert dict(url.query) == {}

    def test_google_is_disabled_without_credentials(self, make_settings: MakeSettings) -> None:
        assert make_settings().google_enabled is False

    def test_google_is_enabled_with_credentials(
        self, make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-id")
        monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "client-secret")

        assert make_settings().google_enabled is True

    @pytest.mark.parametrize("var_name", ["SECRET_KEY", "POSTGRES_PASSWORD", "GOOGLE_CLIENT_SECRET"])
    def test_warns_about_a_default_secret_in_local(
        self, make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch, var_name: str
    ) -> None:
        monkeypatch.setenv(var_name, DEFAULT_SECRET)

        with pytest.warns(UserWarning, match=var_name):
            make_settings()

    @pytest.mark.parametrize("environment", ["staging", "production"])
    @pytest.mark.parametrize("var_name", ["SECRET_KEY", "POSTGRES_PASSWORD", "GOOGLE_CLIENT_SECRET"])
    def test_rejects_a_default_secret_outside_local(
        self, make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch, environment: str, var_name: str
    ) -> None:
        monkeypatch.setenv("ENVIRONMENT", environment)
        monkeypatch.setenv(var_name, DEFAULT_SECRET)

        with pytest.raises(ValueError, match=var_name):
            make_settings()

    def test_requires_the_project_id(self, make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("PROJECT_ID")

        with pytest.raises(ValueError, match="PROJECT_ID"):
            make_settings()
