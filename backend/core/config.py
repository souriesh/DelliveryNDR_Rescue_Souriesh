from decimal import Decimal
from typing import Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigError(Exception):
    """Configuration is missing or invalid. Names the settings, never their values."""


class Settings(BaseSettings):
    """Read from environment variables, falling back to .env. Create it with load()."""

    # hide_input_in_errors: pydantic otherwise prints the values it was given,
    # including the API key when a different setting is the one missing.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    tms_base_url: str
    tms_api_key: SecretStr
    tms_tenant_id: str  # labels stored NDRs, so data from two tenants never mixes
    database_url: SecretStr  # contains the database password
    sarvam_api_key: SecretStr | None = None  # without it the chat works through its buttons only
    # The TMS documents no status for a delivered parcel, so none is assumed. Comma separated.
    tms_delivered_statuses: str = ""
    human_cost_per_chat_inr: Decimal | None = Field(default=None, ge=0)  # staff cost of one taken-over chat
    eval_endpoints: bool = False  # the test hooks in api/evaluation. Off unless a test needs them.
    # Only on a server. See core/door.py.
    frontend_origins: str = ""  # addresses of the console and chat page. Comma separated.

    @classmethod
    def load(cls) -> Self:
        try:
            return cls()
        except ValidationError as exc:
            problems = [
                f"{'.'.join(map(str, e['loc'])).upper()}: {e['msg']}" for e in exc.errors(include_input=False)
            ]
        # Raised outside the except block so the original error, which still
        # holds the input values, is not attached to this one.
        raise ConfigError("Invalid configuration. " + "; ".join(problems))

    @field_validator("tms_base_url")
    @classmethod
    def _check_base_url(cls, value: str) -> str:
        try:
            url = urlsplit(value)
        except ValueError:
            url = urlsplit("")
        local = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1")
        if not url.hostname or not (url.scheme == "https" or local):
            raise ValueError("must be an https URL")
        return value

    @field_validator("tms_tenant_id")
    @classmethod
    def _check_tenant_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value

    @field_validator("database_url")
    @classmethod
    def _check_database_url(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql+asyncpg://"):
            raise ValueError("must start with postgresql+asyncpg://")
        return value

    @property
    def delivered_statuses(self) -> frozenset[str]:
        return frozenset(part.strip() for part in self.tms_delivered_statuses.split(",") if part.strip())

    @property
    def origins(self) -> frozenset[str]:
        return frozenset(part.strip() for part in self.frontend_origins.split(",") if part.strip())

    @field_validator("sarvam_api_key", "human_cost_per_chat_inr", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("tms_api_key", "sarvam_api_key")
    @classmethod
    def _check_api_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        key = value.get_secret_value()
        if not key:
            raise ValueError("must not be blank")
        # Such a key cannot go in a header, and HTTP libraries quote bad headers in errors.
        if not all("!" <= char <= "~" for char in key):
            raise ValueError("must not contain spaces, line breaks or special characters")
        return value
