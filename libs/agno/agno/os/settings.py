from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings


def _resolve_api_docs_enabled(api_docs_enabled: Optional[bool], docs_enabled: Optional[bool]) -> Optional[bool]:
    if api_docs_enabled is not None and docs_enabled is not None and api_docs_enabled != docs_enabled:
        raise ValueError("Received different values for api_docs_enabled and its deprecated alias docs_enabled.")
    return api_docs_enabled if api_docs_enabled is not None else docs_enabled


def _normalize_docs_setting(values: Mapping[str, Any]) -> Dict[str, Any]:
    data = dict(values)
    if "docs_enabled" in data:
        data["api_docs_enabled"] = _resolve_api_docs_enabled(data.get("api_docs_enabled"), data.pop("docs_enabled"))
    return data


class AgentOSSettings(BaseSettings):
    """AgentOS settings. Explicit values override environment variables such as API_DOCS_ENABLED and OS_SECURITY_KEY."""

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

    def __init__(self, **values: Any) -> None:
        # Resolve explicit aliases before BaseSettings merges the environment.
        super().__init__(**_normalize_docs_setting(values))

    def model_copy(self, *, update: Optional[Mapping[str, Any]] = None, deep: bool = False) -> "AgentOSSettings":
        # Pydantic copies updates without resolving validation aliases.
        return super().model_copy(update=_normalize_docs_setting(update) if update else None, deep=deep)

    @property
    def docs_enabled(self) -> bool:
        """Deprecated alias for ``api_docs_enabled``."""
        return self.api_docs_enabled

    @docs_enabled.setter
    def docs_enabled(self, value: bool) -> None:
        self.api_docs_enabled = value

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
