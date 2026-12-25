"""Runtime configuration loading for the backend service."""

from __future__ import annotations

import os
from functools import lru_cache
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.core.runtime_secrets import RuntimeSecretError, get_json_secret

DEFAULT_JWT_ALLOWED_CLAIMS = (
    "user_id",
    "sub",
    "email",
    "display_name",
    "role",
    "tenant_id",
    "session_id",
    "iat",
    "exp",
)


def _is_https_url(url: str) -> bool:
    """Return whether a configured URL uses HTTPS."""
    return urlparse(url).scheme.lower() == "https"


def _parse_csv(value: str | tuple[str, ...] | list[str], *, field_name: str) -> tuple[str, ...]:
    if isinstance(value, tuple) or isinstance(value, list):
        values = tuple(str(item).strip() for item in value if str(item).strip())
    else:
        values = tuple(part.strip() for part in value.split(",") if part.strip())

    if not values:
        raise ValueError(f"{field_name} must contain at least one value")
    return values


class Settings(BaseSettings):
    """Environment-backed runtime settings shared across the backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        frozen=True,
    )

    db_host: str
    db_name: str
    db_user: str
    db_password: str
    db_port: int = 5432
    db_sslmode: str = "require"
    db_connect_timeout: int = 10
    # Bound how long any one session can hold locks, in milliseconds.
    # Without these, the server defaults leave a stuck-but-TCP-alive
    # connection free to hold row/advisory locks for up to a day
    # (idle_in_transaction_session_timeout) or forever (statement_timeout/
    # lock_timeout = 0, disabled) -- see dev-notes/backend/
    # idempotency_recovery_design.md. transaction_timeout (PG17+) is the
    # one that bounds the whole transaction span regardless of whether
    # it's busy, idle, or aborted-but-not-rolled-back; the others layer
    # under it. Values are starting hypotheses, not yet validated against
    # real traffic -- kept well under Lambda's 30s invocation ceiling and
    # the idempotency ledger's 60s staleness window.
    db_lock_timeout_ms: int = 5_000
    db_statement_timeout_ms: int = 10_000
    db_transaction_timeout_ms: int = 20_000
    db_idle_in_transaction_session_timeout_ms: int = 20_000

    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_access_token_ttl: int | None = None
    jwt_refresh_token_ttl: int = 30 * 24 * 60 * 60
    jwt_allowed_claims: str | tuple[str, ...] = DEFAULT_JWT_ALLOWED_CLAIMS
    jwt_expire_hours: int | None = Field(default=None, repr=False)

    auth_cookie_secure: bool | None = None
    auth_cookie_samesite: str = "lax"

    client_id: str
    client_secret: str
    tenant_id: str
    redirect_uri: str
    frontend_url: str
    additional_frontend_urls: str | tuple[str, ...] = ("http://localhost:4200",)
    session_ttl: int = 3600

    aws_region: str
    aws_s3_bucket_name: str
    aws_s3_public_base_url: str
    aws_s3_max_retries: int = 3
    # How long a presigned floor-layout SVG URL stays valid, generated
    # fresh on every read (see storage.resolve_layout_file_url) -- not a
    # session length, just how long that one link keeps working if saved
    # or reloaded from a cached page.
    s3_presigned_url_ttl_seconds: int = 3600

    aws_ses_sender_email: str
    aws_ses_max_retries: int = 3
    aws_retry_initial_delay_seconds: float = 1.0
    aws_retry_max_delay_seconds: float = 10.0

    email_template_dir: str = "templates/email"
    notification_admin_emails: str | tuple[str, ...] = ()

    graph_facilitator_group_id: str | None = None
    graph_role_lookup_retries: int = 2
    graph_role_lookup_backoff_seconds: float = 0.5
    graph_role_sync_enabled: bool = False
    graph_role_sync_interval_minutes: int = 60

    graph_team_sync_enabled: bool = False
    graph_team_sync_interval_minutes: int = 60

    layout_cutover_enabled: bool = True
    layout_cutover_interval_minutes: int = 5

    # Which login email domain (if any) gets routed to an SSO
    # gateway (see /auth/login) instead of the direct Microsoft OAuth
    # flow. Unset/empty by default -- safe-merged: every email uses the
    # direct flow against this tenant's own CLIENT_ID/TENANT_ID. Set to a
    # real domain (e.g. "example.com") only once the gateway's target
    # tenant is meant to be split off and actually has data. DB-driven,
    # per-tenant routing (storing domains on the tenants table) is a
    # planned future replacement for this -- skipped for now.
    gateway_sso_hostname: str | None = None
    # Login page of that gateway. Without it, the direct flow is used.
    gateway_sso_login_url: str | None = None

    app_log_level: str = "INFO"
    app_trace_functions: bool = False

    @field_validator("frontend_url")
    @classmethod
    def _strip_frontend_url(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("auth_cookie_samesite")
    @classmethod
    def _validate_cookie_samesite(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"lax", "strict", "none"}:
            raise ValueError("auth_cookie_samesite must be one of: lax, strict, none")
        return normalized

    @model_validator(mode="after")
    def _apply_derived_defaults(self) -> Settings:
        access_token_ttl = self.jwt_access_token_ttl
        if access_token_ttl is None:
            access_token_ttl = (
                self.jwt_expire_hours * 3600
                if self.jwt_expire_hours is not None
                else 900
            )
            object.__setattr__(self, "jwt_access_token_ttl", access_token_ttl)

        if access_token_ttl <= 0:
            raise ValueError("jwt_access_token_ttl must be greater than zero")

        if self.jwt_refresh_token_ttl <= 0:
            raise ValueError("jwt_refresh_token_ttl must be greater than zero")

        if self.session_ttl <= 0:
            raise ValueError("session_ttl must be greater than zero")

        if self.auth_cookie_secure is None:
            object.__setattr__(
                self,
                "auth_cookie_secure",
                _is_https_url(self.frontend_url) or _is_https_url(self.redirect_uri),
            )

        object.__setattr__(
            self,
            "jwt_allowed_claims",
            _parse_csv(self.jwt_allowed_claims, field_name="jwt_allowed_claims"),
        )

        object.__setattr__(
            self,
            "notification_admin_emails",
            _parse_optional_csv(self.notification_admin_emails),
        )

        object.__setattr__(
            self,
            "additional_frontend_urls",
            tuple(
                url.rstrip("/")
                for url in _parse_optional_csv(self.additional_frontend_urls)
            ),
        )

        if self.aws_s3_max_retries < 0:
            raise ValueError("aws_s3_max_retries must be greater than or equal to zero")
        if self.s3_presigned_url_ttl_seconds <= 0:
            raise ValueError("s3_presigned_url_ttl_seconds must be greater than zero")
        if self.aws_ses_max_retries < 0:
            raise ValueError("aws_ses_max_retries must be greater than or equal to zero")
        if self.aws_retry_initial_delay_seconds <= 0:
            raise ValueError("aws_retry_initial_delay_seconds must be greater than zero")
        if self.aws_retry_max_delay_seconds < self.aws_retry_initial_delay_seconds:
            raise ValueError(
                "aws_retry_max_delay_seconds must be greater than or equal to aws_retry_initial_delay_seconds"
            )
        if self.graph_role_lookup_retries < 0:
            raise ValueError("graph_role_lookup_retries must be greater than or equal to zero")
        if self.graph_role_lookup_backoff_seconds < 0:
            raise ValueError("graph_role_lookup_backoff_seconds must be greater than or equal to zero")
        if self.graph_role_sync_interval_minutes <= 0:
            raise ValueError("graph_role_sync_interval_minutes must be greater than zero")
        if self.graph_team_sync_interval_minutes <= 0:
            raise ValueError("graph_team_sync_interval_minutes must be greater than zero")
        if self.layout_cutover_interval_minutes <= 0:
            raise ValueError("layout_cutover_interval_minutes must be greater than zero")

        graph_group_id = str(self.graph_facilitator_group_id or "").strip()
        object.__setattr__(
            self,
            "graph_facilitator_group_id",
            graph_group_id or None,
        )

        gateway_sso_hostname = str(self.gateway_sso_hostname or "").strip().lower()
        object.__setattr__(
            self,
            "gateway_sso_hostname",
            gateway_sso_hostname or None,
        )

        return self

    @property
    def auth_url(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/authorize"

    @property
    def token_url(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token"

    @property
    def jwks_url(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}/discovery/v2.0/keys"

    @property
    def backend_base_url(self) -> str:
        """This backend's own public base URL, derived from redirect_uri
        (which is always "{backend_base_url}/auth/callback") rather than a
        separate configured value that could drift out of sync with it."""
        suffix = "/auth/callback"
        if self.redirect_uri.endswith(suffix):
            return self.redirect_uri[: -len(suffix)]
        return self.redirect_uri.rsplit("/", 1)[0]

    @property
    def cors_allowed_origins(self) -> tuple[str, ...]:
        """Return every frontend origin allowed to call this API."""
        origins = (self.frontend_url, *self.additional_frontend_urls)
        seen: dict[str, None] = {}
        for origin in origins:
            seen.setdefault(origin, None)
        return tuple(seen)

    @property
    def db_config(self) -> dict[str, object]:
        """Return connection arguments expected by ``psycopg2.connect``."""
        return {
            "host": self.db_host,
            "dbname": self.db_name,
            "user": self.db_user,
            "password": self.db_password,
            "port": self.db_port,
            "sslmode": self.db_sslmode,
            "connect_timeout": self.db_connect_timeout,
            # Session-level GUCs applied at connection startup, before any
            # statement runs -- see the db_*_timeout_ms fields above.
            "options": (
                f"-c lock_timeout={self.db_lock_timeout_ms} "
                f"-c statement_timeout={self.db_statement_timeout_ms} "
                f"-c transaction_timeout={self.db_transaction_timeout_ms} "
                f"-c idle_in_transaction_session_timeout="
                f"{self.db_idle_in_transaction_session_timeout_ms}"
            ),
        }


def _parse_optional_csv(value: str | tuple[str, ...] | list[str]) -> tuple[str, ...]:
    if value == "" or value == ():
        return ()
    return _parse_csv(value, field_name="notification_admin_emails")


def _required_secret_value(
    payload: dict[str, object],
    key: str,
    *,
    secret_name: str,
) -> str:
    value = str(payload.get(key) or "").strip()
    if not value:
        raise RuntimeSecretError(
            f"{secret_name} is missing the required '{key}' value."
        )
    return value


def _runtime_secret_settings() -> dict[str, object]:
    database_secret_arn = os.getenv("DATABASE_SECRET_ARN", "").strip()
    application_secret_arn = os.getenv("APPLICATION_SECRET_ARN", "").strip()

    if not database_secret_arn and not application_secret_arn:
        return {}

    if not database_secret_arn or not application_secret_arn:
        raise RuntimeSecretError(
            "DATABASE_SECRET_ARN and APPLICATION_SECRET_ARN must both be configured."
        )

    database_secret = get_json_secret(database_secret_arn)
    application_secret = get_json_secret(application_secret_arn)

    try:
        database_port = int(database_secret.get("port", 5432))
    except (TypeError, ValueError) as exc:
        raise RuntimeSecretError(
            "The database secret contains an invalid 'port' value."
        ) from exc

    if not 1 <= database_port <= 65535:
        raise RuntimeSecretError(
            "The database secret 'port' must be between 1 and 65535."
        )

    return {
        "db_host": _required_secret_value(
            database_secret,
            "host",
            secret_name="Database secret",
        ),
        "db_user": _required_secret_value(
            database_secret,
            "username",
            secret_name="Database secret",
        ),
        "db_password": _required_secret_value(
            database_secret,
            "password",
            secret_name="Database secret",
        ),
        "db_port": database_port,
        "jwt_secret": _required_secret_value(
            application_secret,
            "jwt_secret",
            secret_name="Application secret",
        ),
        "client_secret": _required_secret_value(
            application_secret,
            "microsoft_client_secret",
            secret_name="Application secret",
        ),
    }

@lru_cache
def get_settings() -> Settings:
    """Build and cache the backend settings object."""
    return Settings(**_runtime_secret_settings())
