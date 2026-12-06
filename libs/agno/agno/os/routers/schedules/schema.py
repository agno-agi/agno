"""Pydantic request/response models for the schedule API."""

import re
import unicodedata
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, PrivateAttr, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema

from agno.scheduler.cron import CRON_NAMES_DIFFER, one_cron

_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9 ._-]*$")


def _use_sent_cron(model: Any) -> None:
    """Store the cron an update sent under either name in cron_expr, which the handlers read."""
    sent = model.model_fields_set
    if {"cron", "cron_expr"} <= sent and model.cron != model.cron_expr:
        raise ValueError(CRON_NAMES_DIFFER)
    if "cron" in sent:
        model.cron_expr = model.cron


class ScheduleCreate(BaseModel):
    name: str = Field(..., max_length=255)
    cron: str = Field(
        default="",
        max_length=128,
        exclude=True,
        description="An empty or omitted cron makes the schedule on demand; it runs only through trigger.",
    )
    # The earlier name of cron: still read, and left out of the schema.
    cron_expr: SkipJsonSchema[str] = Field(default="", max_length=128)
    endpoint: str = Field(..., max_length=512)
    method: str = Field(default="POST", max_length=10)
    description: Optional[str] = Field(default=None, max_length=1024)
    payload: Optional[Dict[str, Any]] = None
    timezone: str = Field(default="UTC", max_length=64)
    timeout_seconds: int = Field(default=3600, ge=1, le=86400)
    max_retries: int = Field(default=0, ge=0, le=10)
    retry_delay_seconds: int = Field(default=60, ge=1, le=3600)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not _NAME_PATTERN.match(v):
            raise ValueError("Name must start with alphanumeric and contain only alphanumeric, spaces, '.', '_', '-'")
        return v

    @field_validator("method")
    @classmethod
    def validate_method(cls, v: str) -> str:
        v = v.upper()
        if v not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise ValueError("Method must be GET, POST, PUT, PATCH, or DELETE")
        return v

    @field_validator("endpoint")
    @classmethod
    def validate_endpoint(cls, v: str) -> str:
        if not v.startswith("/"):
            raise ValueError("Endpoint must start with '/'")
        if "://" in v:
            raise ValueError("Endpoint must be a path, not a full URL")
        # A control character makes the URL unsendable, so the schedule would fail on every trigger.
        if any(c.isspace() or unicodedata.category(c) == "Cc" for c in v):
            raise ValueError("Endpoint must not contain whitespace or control characters")
        return v

    @model_validator(mode="after")
    def one_cron_value(self) -> "ScheduleCreate":
        # An empty value is the default, so it does not count as given.
        cron = one_cron(self.cron or None, self.cron_expr or None)
        if cron is not None:
            self.cron = self.cron_expr = cron
        return self


class ScheduleUpdate(BaseModel):
    # Populated by the Routine handler after loading the row. Never populated from request JSON.
    _routine_before: Optional[Dict[str, Any]] = PrivateAttr(default=None)
    _binding_selected: bool = PrivateAttr(default=False)

    name: Optional[str] = Field(default=None, max_length=255)
    cron: Optional[str] = Field(
        default=None,
        max_length=128,
        exclude=True,
        description="An empty cron makes the schedule on demand; it runs only through trigger. Omit to keep the current cron.",
    )
    # The earlier name of cron: still read, and left out of the schema.
    cron_expr: SkipJsonSchema[Optional[str]] = Field(default=None, max_length=128)
    endpoint: Optional[str] = Field(default=None, max_length=512)
    method: Optional[str] = Field(default=None, max_length=10)
    description: Optional[str] = Field(default=None, max_length=1024)
    payload: Optional[Dict[str, Any]] = None
    timezone: Optional[str] = Field(default=None, max_length=64)
    timeout_seconds: Optional[int] = Field(default=None, ge=1, le=86400)
    max_retries: Optional[int] = Field(default=None, ge=0, le=10)
    retry_delay_seconds: Optional[int] = Field(default=None, ge=1, le=3600)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not _NAME_PATTERN.match(v):
            raise ValueError("Name must start with alphanumeric and contain only alphanumeric, spaces, '.', '_', '-'")
        return v

    @field_validator("method")
    @classmethod
    def validate_method(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            v = v.upper()
            if v not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                raise ValueError("Method must be GET, POST, PUT, PATCH, or DELETE")
        return v

    @field_validator("endpoint")
    @classmethod
    def validate_endpoint(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            if not v.startswith("/"):
                raise ValueError("Endpoint must start with '/'")
            if "://" in v:
                raise ValueError("Endpoint must be a path, not a full URL")
            if any(c.isspace() or unicodedata.category(c) == "Cc" for c in v):
                raise ValueError("Endpoint must not contain whitespace or control characters")
        return v

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> "ScheduleUpdate":
        non_nullable = (
            "name",
            "cron",
            "cron_expr",
            "endpoint",
            "method",
            "timezone",
            "timeout_seconds",
            "max_retries",
            "retry_delay_seconds",
        )
        data = self.model_dump(exclude_unset=True)
        if "cron" in self.model_fields_set:
            data["cron"] = self.cron
        for field_name in non_nullable:
            if field_name in data and data[field_name] is None:
                raise ValueError(f"'{field_name}' cannot be set to null")
        _use_sent_cron(self)
        return self


class ScheduleResponse(BaseModel):
    id: str
    # ``None`` is an unowned (system) schedule, which the executor fires unscoped.
    user_id: Optional[str] = None
    name: str
    description: Optional[str] = None
    method: str
    endpoint: str
    payload: Optional[Dict[str, Any]] = None
    cron: Optional[str] = None
    cron_expr: Optional[str] = Field(default=None, description="The earlier name of cron; it holds the same value.")
    timezone: str
    timeout_seconds: int
    max_retries: int
    retry_delay_seconds: int
    enabled: bool
    next_run_at: Optional[int] = None
    # Control-plane provenance: which plane manages the row ("studio" for
    # builder-created schedules), the exact component it targets, and - when
    # the system disabled it - why (for example "target_archived:agent:x").
    managed_by: Optional[str] = None
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    disabled_reason: Optional[str] = None
    created_at: Optional[int] = None
    updated_at: Optional[int] = None

    @model_validator(mode="before")
    @classmethod
    def cron_under_both_names(cls, data: Any) -> Any:
        """A stored row has cron_expr only; the response carries it as cron too."""
        if isinstance(data, dict) and "cron" not in data and "cron_expr" in data:
            return {**data, "cron": data["cron_expr"]}
        return data

    @field_validator("cron", "cron_expr", mode="before")
    @classmethod
    def public_cron(cls, value: Optional[str]) -> Optional[str]:
        from agno.scheduler.cron import is_on_demand

        return None if value is None or is_on_demand(value) else value

    @field_validator("payload", mode="before")
    @classmethod
    def hide_authorization(cls, value: Any) -> Any:
        from agno.run.authorization import public_payload

        return public_payload(value)


class ScheduleStateResponse(BaseModel):
    """Trimmed response for state-changing operations (enable/disable)."""

    id: str
    name: str
    enabled: bool
    next_run_at: Optional[int] = None
    updated_at: Optional[int] = None


class ScheduleRunResponse(BaseModel):
    triggered_by: Optional[str] = None
    id: str
    schedule_id: str
    # Execution identity: the principal used to execute the run, including a bound Routine service account.
    user_id: Optional[str] = None
    attempt: int
    triggered_at: Optional[int] = None
    completed_at: Optional[int] = None
    status: str
    status_code: Optional[int] = None
    run_id: Optional[str] = None
    session_id: Optional[str] = None
    error: Optional[str] = None
    input: Optional[Dict[str, Any]] = None
    output: Optional[Dict[str, Any]] = None
    requirements: Optional[List[Dict[str, Any]]] = None
    created_at: Optional[int] = None
