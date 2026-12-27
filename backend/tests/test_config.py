import traceback

import pytest

from core.config import ConfigError, Settings

URL = "https://tms.test"
KEY = "tms-secret-value"
DB_PASSWORD = "db-secret-value"
DATABASE_URL = f"postgresql+asyncpg://ndr:{DB_PASSWORD}@localhost/ndr"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch, tmp_path):
    """Run where the real .env cannot be found."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TMS_BASE_URL", raising=False)
    monkeypatch.delenv("TMS_API_KEY", raising=False)
    monkeypatch.setenv("TMS_TENANT_ID", "test")
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    return tmp_path


def load_error() -> str:
    """The error as a crash would show it, including anything attached to it."""
    with pytest.raises(ConfigError) as caught:
        Settings.load()
    error = caught.value
    assert error.__cause__ is None
    assert error.__context__ is None
    return "".join(traceback.format_exception(error)) + repr(error)


def test_valid_configuration_hides_the_key(monkeypatch):
    monkeypatch.setenv("TMS_BASE_URL", URL)
    monkeypatch.setenv("TMS_API_KEY", KEY)
    settings = Settings.load()
    assert settings.tms_api_key.get_secret_value() == KEY
    text = f"{settings} {settings!r} {settings.model_dump()}"
    assert KEY not in text
    assert DB_PASSWORD not in text


def test_missing_url_does_not_reveal_the_key(monkeypatch):
    monkeypatch.setenv("TMS_API_KEY", KEY)
    text = load_error()
    assert "TMS_BASE_URL" in text
    assert KEY not in text


def test_missing_url_does_not_reveal_a_key_from_the_env_file(clean_environment):
    (clean_environment / ".env").write_text(f"TMS_API_KEY={KEY}\n")
    text = load_error()
    assert "TMS_BASE_URL" in text
    assert KEY not in text


def test_direct_construction_does_not_reveal_the_key_either(monkeypatch):
    monkeypatch.setenv("TMS_API_KEY", KEY)
    with pytest.raises(ValueError) as caught:
        Settings()
    assert KEY not in f"{caught.value} {caught.value!r}"


def test_missing_key(monkeypatch):
    monkeypatch.setenv("TMS_BASE_URL", URL)
    assert "TMS_API_KEY" in load_error()


def test_everything_missing_names_both_settings():
    text = load_error()
    assert "TMS_BASE_URL" in text
    assert "TMS_API_KEY" in text


@pytest.mark.parametrize(
    "url", ["", "tms.test", "http://tms.test", "ftp://tms.test", "https://", "https://[bad"]
)
def test_invalid_url(monkeypatch, url):
    monkeypatch.setenv("TMS_BASE_URL", url)
    monkeypatch.setenv("TMS_API_KEY", KEY)
    text = load_error()
    assert "must be an https URL" in text
    assert KEY not in text


@pytest.mark.parametrize("key", ["", " ", f"{KEY} ", f"{KEY}\nX: y", f"{KEY}\u00e9"])
def test_invalid_key_is_never_shown(monkeypatch, key):
    monkeypatch.setenv("TMS_BASE_URL", URL)
    monkeypatch.setenv("TMS_API_KEY", key)
    text = load_error()
    assert "TMS_API_KEY" in text
    assert KEY not in text


def test_local_http_url_is_allowed(monkeypatch):
    monkeypatch.setenv("TMS_BASE_URL", "http://localhost:8000")
    monkeypatch.setenv("TMS_API_KEY", KEY)
    assert Settings.load().tms_base_url == "http://localhost:8000"


@pytest.mark.parametrize("url", ["", f"postgres://ndr:{DB_PASSWORD}@localhost/ndr"])
def test_invalid_database_url_does_not_reveal_the_password(monkeypatch, url):
    monkeypatch.setenv("TMS_BASE_URL", URL)
    monkeypatch.setenv("TMS_API_KEY", KEY)
    monkeypatch.setenv("DATABASE_URL", url)
    text = load_error()
    assert "DATABASE_URL" in text
    assert DB_PASSWORD not in text


def test_blank_tenant_id(monkeypatch):
    monkeypatch.setenv("TMS_BASE_URL", URL)
    monkeypatch.setenv("TMS_API_KEY", KEY)
    monkeypatch.setenv("TMS_TENANT_ID", " ")
    assert "TMS_TENANT_ID" in load_error()


def test_web_addresses_are_split(monkeypatch):
    monkeypatch.setenv("TMS_BASE_URL", URL)
    monkeypatch.setenv("TMS_API_KEY", KEY)
    monkeypatch.setenv("FRONTEND_ORIGINS", "https://a.test, https://b.test")
    assert Settings.load().origins == {"https://a.test", "https://b.test"}
