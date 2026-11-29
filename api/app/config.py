"""The one configuration module. Every setting comes from environment variables (or api/.env).

Error messages name the variable that is wrong but never repeat its value, because the value
may be a password.
"""

import os
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parent.parent
# Another settings file can be named for one terminal, such as .env.production:
# set NXTROLE_ENV_FILE. A relative name is looked for in the api folder.
ENV_FILE = API_DIR / os.environ.get("NXTROLE_ENV_FILE", ".env")
EXAMPLE_FILE = "api/.env.example"
# Ignored by git (see .gitignore: var/).
DEFAULT_STORAGE_DIR = API_DIR / "var" / "uploads"
DEFAULT_EMBEDDING_CACHE_DIR = API_DIR / "var" / "models"

DATABASE_PREFIX = "postgresql+psycopg://"
REDIS_PREFIXES = ("redis://", "rediss://")
# A shorter signing secret could be guessed.
MIN_SECRET_LENGTH = 32
SETUP_HINT = "Run, in the api folder:  uv run python -m app.cli setup-local"


class ConfigError(Exception):
    """Raised when settings are missing or invalid. The message is safe to print."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        # An empty value counts as missing.
        env_ignore_empty=True,
        extra="ignore",
    )

    app_env: Literal["local", "test", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # The API connects with this. In real use it is a limited user (D-039).
    database_url: SecretStr
    redis_url: SecretStr

    # The database owner: migrations and the account commands only, never the running API.
    migration_database_url: SecretStr | None = None
    # Signs the 15-minute access tokens.
    jwt_secret: SecretStr | None = None

    # Sign-in attempts allowed per minute from one network address.
    login_rate_per_minute: int = Field(default=5, ge=1, le=10_000)
    # How many forwarding servers in front of the API are ours. Their record of the
    # visitor's address is trusted; anything a visitor sends is not.
    trusted_proxy_count: int = Field(default=0, ge=0, le=5)

    # The AI provider (D-024). Without the key, AI features say they are not set up.
    groq_api_key: SecretStr | None = None
    # The day the owner confirmed Zero Data Retention is on in Groq's console. No personal
    # data is sent to AI without it (D-053).
    groq_zdr_confirmed_on: date | None = None
    # Which Groq models play each part (D-053).
    ai_main_model: str = "openai/gpt-oss-120b"
    ai_small_model: str = "openai/gpt-oss-20b"
    ai_judge_model: str = "qwen/qwen3.8-27b"
    # Groq's limits for each model. Read yours at console.groq.com/settings/limits.
    ai_requests_per_minute: int = Field(default=30, ge=1)
    ai_requests_per_day: int = Field(default=1_000, ge=1)
    ai_tokens_per_minute: int = Field(default=8_000, ge=1_000)
    ai_tokens_per_day: int = Field(default=200_000, ge=1_000)

    # Where uploaded files are kept on this computer. Production uses private storage.
    storage_dir: Path = DEFAULT_STORAGE_DIR
    # "supabase" keeps uploads in a private bucket (production).
    storage_backend: Literal["local", "supabase"] = "local"
    storage_bucket: str = "nxtrole-files"
    supabase_url: str | None = None
    supabase_secret_key: SecretStr | None = None
    # Where the local search model is kept after its one download.
    embedding_cache_dir: Path = DEFAULT_EMBEDDING_CACHE_DIR
    # Off on a host too small for the model: search then goes by words only.
    search_by_meaning: bool = True
    # True when the database is reached through a pooler that gives each transaction any
    # connection (port 6543 at Supabase): prepared statements must then be off.
    database_pooled: bool = False
    # Changes one person may make in a minute, over all screens together.
    writes_per_minute: int = Field(default=120, ge=10, le=10_000)
    # The most jobs scored by AI in one run (D-033).
    score_limit: int = Field(default=30, ge=1, le=100)
    # Web push keys, made by "app.cli generate-vapid". Alerts are off without them.
    vapid_public_key: str | None = None
    vapid_private_key: SecretStr | None = None
    # A contact for the push services: "mailto:..." or a web address.
    vapid_subject: str | None = None

    # The address people use NxtRole at: the Gmail script posts to it and Google sends the
    # calendar sign-in back to it.
    public_url: str = "http://localhost:3000"
    # Encrypts the few secrets NxtRole must be able to read again, such as the Gmail
    # script's key and the calendar token. Made by "app.cli setup-local" (D-066).
    app_encryption_key: SecretStr | None = None
    # Google Calendar, from your own Google Cloud project. Off without both.
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: SecretStr | None = None
    # Error reports (optional). Nothing personal is sent.
    sentry_dsn: SecretStr | None = None
    # AI call tracing (optional): model, tokens and time only, never any text.
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "https://cloud.langfuse.com"

    # Used only by the automated tests (the owner of the test database).
    test_database_url: SecretStr | None = None
    test_redis_url: SecretStr | None = None

    @field_validator("database_url", "migration_database_url", "test_database_url")
    @classmethod
    def check_database_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and not value.get_secret_value().startswith(DATABASE_PREFIX):
            raise ValueError(f"must start with {DATABASE_PREFIX}")
        return value

    @field_validator("redis_url", "test_redis_url")
    @classmethod
    def check_redis_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and not value.get_secret_value().startswith(REDIS_PREFIXES):
            raise ValueError("must start with redis:// or rediss://")
        return value

    @field_validator("jwt_secret")
    @classmethod
    def check_jwt_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < MIN_SECRET_LENGTH:
            raise ValueError(f"must be at least {MIN_SECRET_LENGTH} characters long")
        return value

    @field_validator("supabase_url")
    @classmethod
    def check_supabase_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("https://"):
            raise ValueError("must start with https://")
        return value.rstrip("/") if value else None

    @model_validator(mode="after")
    def check_storage(self) -> "Settings":
        if self.storage_backend == "supabase" and not (
            self.supabase_url and self.supabase_secret_key
        ):
            raise ValueError("STORAGE_BACKEND=supabase needs SUPABASE_URL and SUPABASE_SECRET_KEY")
        return self

    @field_validator("public_url", "langfuse_host")
    @classmethod
    def check_web_address(cls, value: str) -> str:
        if not value.startswith(("https://", "http://localhost", "http://127.0.0.1")):
            raise ValueError("must start with https:// (http:// only for this computer)")
        return value.rstrip("/")

    @field_validator("app_encryption_key")
    @classmethod
    def check_encryption_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            try:
                Fernet(value.get_secret_value())
            except ValueError:
                raise ValueError(f"is not a key made by setup-local. {SETUP_HINT}") from None
        return value

    def require_jwt_secret(self) -> str:
        if self.jwt_secret is None:
            raise ConfigError(f"JWT_SECRET is missing. {SETUP_HINT}")
        return self.jwt_secret.get_secret_value()

    def require_migration_database_url(self) -> str:
        if self.migration_database_url is None:
            raise ConfigError(f"MIGRATION_DATABASE_URL is missing. {SETUP_HINT}")
        return self.migration_database_url.get_secret_value()


def describe_errors(error: ValidationError) -> str:
    """Turn a validation error into plain lines that name variables and never show values."""
    lines = []
    for item in error.errors(include_input=False, include_url=False):
        name = str(item["loc"][0]).upper() if item["loc"] else "SETTINGS"
        if item["type"] == "missing":
            lines.append(f"  - {name} is missing")
        else:
            lines.append(f"  - {name} is invalid: {item['msg'].removeprefix('Value error, ')}")
    return "\n".join(lines)


def load_settings(env_file: Path | None = ENV_FILE) -> Settings:
    try:
        return Settings(_env_file=env_file)
    except ValidationError as error:
        raise ConfigError(
            "NxtRole cannot start because some settings are wrong:\n"
            f"{describe_errors(error)}\n"
            f"See {EXAMPLE_FILE} for the full list, then fill in api/.env "
            "(or run scripts/new-local-env.ps1 for local development)."
        ) from None


@lru_cache
def get_settings() -> Settings:
    return load_settings()
