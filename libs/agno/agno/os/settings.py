from __future__ import annotations

from typing import Any, List, Mapping, Optional

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing_extensions import Self


class AgentOSSettings(BaseSettings):
    """AgentOS settings. Explicit values override environment variables such as API_DOCS_ENABLED and OS_SECURITY_KEY."""

    model_config = SettingsConfigDict(env_prefix_target="all")

    env: str = "dev"

    # Set to False to disable Swagger UI, ReDoc and the OpenAPI schema.
    api_docs_enabled: bool = Field(default=True, validation_alias=AliasChoices("api_docs_enabled", "docs_enabled"))

    # Set to False to stop calculating metrics; the metrics already calculated are still served
    metrics_calculation_enabled: bool = True

    # Seconds between metrics calculations in the background
    metrics_calculation_interval_seconds: int = 60

    # Days one OS metrics route may cover; a longer window gets a 422
    os_metrics_max_window_days: int = Field(
        default=3660, description="Maximum number of days one OS metrics request may cover"
    )

    # Authentication settings
    os_security_key: Optional[str] = Field(default=None, description="Bearer token for API authentication")

    # Authorization flag - when True, JWT middleware handles auth and security key validation is skipped
    authorization_enabled: bool = Field(default=False, description="Whether JWT authorization is enabled")

    # Seconds to cache a successful service-account token verification in-process, to
    # avoid a database lookup on every request. Revocation takes effect within this
    # window across worker processes (immediately on the worker that processes the
    # revoke). PublicSurface always checks the database on each request.
    service_account_cache_ttl_seconds: int = Field(
        default=30,
        description="Service account verification cache TTL in seconds. Set to 0 to disable caching. "
        "AgentOS always disables this cache when PublicSurface is configured.",
    )

    # Cors origin list to allow requests from.
    # This list is set using the set_cors_origin_list validator
    cors_origin_list: Optional[List[str]] = Field(default=None, validate_default=True)

    def model_copy(self, *, update: Optional[Mapping[str, Any]] = None, deep: bool = False) -> Self:
        # Pydantic applies copy updates without resolving validation aliases.
        if update and "docs_enabled" in update:
            update = dict(update)
            update.setdefault("api_docs_enabled", update.pop("docs_enabled"))
        return super().model_copy(update=update, deep=deep)

    @field_validator("cors_origin_list", mode="before")
    def set_cors_origin_list(cls, cors_origin_list):
        valid_cors = cors_origin_list or []

        # Add Agno domains to cors origin list
        valid_cors.extend(
            [
                "http://localhost:3000",
                "https://agno.com",
                "https://www.agno.com",
                "https://app.agno.com",
                "https://os-stg.agno.com",
                "https://os.agno.com",
            ]
        )

        return valid_cors


# Keep existing imports and settings=AgnoAPISettings(...) working.
AgnoAPISettings = AgentOSSettings
