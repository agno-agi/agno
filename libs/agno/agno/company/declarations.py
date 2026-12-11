"""Validated declarations shared by code, YAML and blank-deployment setup."""

from typing import TYPE_CHECKING, Any, Dict, List, Literal, Mapping, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from agno.db.schemas.sources import validate_source_fields
from agno.registry._reserved import MINI_AGENT_ID

if TYPE_CHECKING:
    from agno.os.authz.service_account import ServiceAccount


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Optional[str] = None
    type: Literal["git", "github", "markdown", "website", "slack"]
    reference: str
    credential_ref: Optional[str] = None
    config: Dict[str, Any] = Field(default_factory=dict)
    # The events this Source receives as they happen, through its system's interface on AgentOS.
    # True subscribes to every event the type supports. Kept in config, where the Source row holds it.
    subscribe: Union[bool, List[str], None] = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def validate_reader(self):
        if self.subscribe:
            from agno.db.schemas.sources import subscribe_config

            self.config = subscribe_config(self.type, self.config, self.subscribe)
            self.subscribe = None
        validate_source_fields(self.model_dump(exclude={"id"}))
        return self


def _renamed(data: Any, old: str, new: str) -> Any:
    """Read a field given under the name it had in agno 3.2.0."""
    if isinstance(data, dict) and old in data:
        if new in data:
            raise ValueError(f"Give {new} or {old}, not both")
        data = {new if key == old else key: value for key, value in data.items()}
    return data


def _cron_under_one_name(data: Any) -> Any:
    """Read cron given as cron_expr, its earlier name; two different values are refused."""
    if isinstance(data, dict) and "cron_expr" in data:
        from agno.scheduler.cron import one_cron

        data = dict(data)
        earlier = data.pop("cron_expr")
        # Only null and the empty string count as not given; anything else is checked as a cron.
        cron, earlier_given = (None if value in (None, "") else value for value in (data.get("cron"), earlier))
        given = one_cron(cron, earlier_given)
        data["cron"] = given if given is not None else data.get("cron", earlier)
    return data


class AcceptanceScope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    goal_ids: Optional[List[str]] = None
    project_ids: Optional[List[Optional[str]]] = None

    @model_validator(mode="before")
    @classmethod
    def read_product_ids(cls, data: Any) -> Any:
        """product_ids is the 3.2.0 name of goal_ids, in declarations and in stored policies."""
        return _renamed(data, "product_ids", "goal_ids")

    @property
    def product_ids(self) -> Optional[List[str]]:
        """The 3.2.0 name of goal_ids."""
        return self.goal_ids

    @product_ids.setter
    def product_ids(self, value: Optional[List[str]]) -> None:
        self.goal_ids = value

    def model_copy(self, *, update: Optional[Mapping[str, Any]] = None, deep: bool = False) -> "AcceptanceScope":
        """A copy. ``product_ids`` in ``update`` is the 3.2.0 name of ``goal_ids``."""
        return super().model_copy(update=_renamed(dict(update or {}), "product_ids", "goal_ids"), deep=deep)


class AcceptanceLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    max_acceptances: int = Field(1, ge=1)
    expires_at: int = Field(ge=1)


def _default_executor(data: Any) -> Any:
    """Leave out a null executor so Mini Agent applies; one executor field without the other is an error."""
    if isinstance(data, dict):
        named = [key for key in ("executor_type", "executor_id") if data.get(key) is not None]
        if len(named) == 1:
            raise ValueError("Give executor_type and executor_id together, or leave both out to use Mini Agent")
        if not named:
            data = {key: value for key, value in data.items() if key not in ("executor_type", "executor_id")}
    return data


class AutoAccept(BaseModel):
    """What happens to a Routine's proposals with no person. Every field has a default.

    The Routine's Tasks are accepted and run, and finished work waits In review for a person. A Task
    runs on the executor its proposal suggests, or on default_executor when it suggests none.
    executors limits which executors a proposal may suggest; left out, any registered executor is
    accepted. Mini Agent and default_executor are always allowed. approve_projects also approves a
    Project the Routine proposed when one of its Tasks is accepted; turn it off for a person to
    approve each Project. max_open is the most Tasks of this Routine that may be Ready, In progress
    or In review at once; it applies when limits is not set. limits adds a lifetime count and an expiry.
    """

    model_config = ConfigDict(extra="forbid", strict=True)
    default_executor: str = Field(default=MINI_AGENT_ID, min_length=1)
    executors: Optional[List[str]] = None
    source_ids: Optional[List[str]] = None
    work_scope: Optional[AcceptanceScope] = None
    required_checks: List[str] = Field(default_factory=lambda: ["executor_registered"], min_length=1)
    limits: Optional[AcceptanceLimits] = None
    complete_projects: bool = False
    approve_projects: bool = True
    max_open: int = Field(5, ge=1)

    # The executor_type a policy was sent or saved with. The policy names executors by ID, so this is
    # kept only to be checked against the registered component.
    _sent_executor_type: Optional[str] = PrivateAttr(default=None)

    @model_validator(mode="wrap")
    @classmethod
    def read_saved_executor(cls, data: Any, handler: Any) -> Any:
        """A policy that names executor_type and executor_id allows that one executor, uses it by
        default, and approves no Project unless it says so."""
        sent = data.get("executor_type") if isinstance(data, dict) else None
        if isinstance(data, dict) and ("executor_type" in data or "executor_id" in data):
            if "default_executor" in data or "executors" in data:
                # The Routine API returns both forms, so a policy read from it can be sent back as it is.
                if data.get("executor_id") != data.get("default_executor"):
                    raise ValueError("executor_id and default_executor name different executors: send one")
                data = {key: value for key, value in data.items() if key not in ("executor_type", "executor_id")}
            else:
                data = _default_executor(data)
                executor_id = data.get("executor_id")
                data = {key: value for key, value in data.items() if key not in ("executor_type", "executor_id")}
                if executor_id is not None:
                    # This shape is from when a policy approved no Project. It reads the same from a
                    # request and from storage.
                    data = {
                        "approve_projects": False,
                        **data,
                        "default_executor": executor_id,
                        "executors": [executor_id],
                    }
        policy = handler(data)
        if not isinstance(data, AutoAccept):
            # A policy passed as an object keeps the type it was built with.
            policy._sent_executor_type = sent
        return policy


RoutineSkill = Literal["scan-sources", "propose-task"]


class Routine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    template: Optional[Literal["refresh", "intake", "summary"]] = None
    skills: List[RoutineSkill] = Field(
        default_factory=list, description="Built-in skills applied in order alongside the Routine instructions."
    )
    executor_type: Literal["agent", "team", "workflow"] = "agent"
    executor_id: str = Field(default=MINI_AGENT_ID, min_length=1)
    cron: Optional[str] = Field(default=None, description="Cron expression; omit or null for an on-demand Routine.")
    timezone: str = "UTC"
    enabled: bool = Field(default=True, description="Initial enabled state; existing routines retain later edits.")
    instructions: Optional[str] = None
    auto_accept: Union[Literal[False], AutoAccept] = Field(
        default=False,
        description="True is AutoAccept() with every default. Applied when the Routine is first created; "
        "an existing Routine keeps its stored setting.",
    )

    service_account: Optional[str] = Field(default=None, description="Workspace service account for this Routine.")

    @field_validator("service_account", mode="before")
    @classmethod
    def account_name(cls, value: Any) -> Any:
        from agno.db.schemas.service_accounts import is_valid_service_account_name

        name = value
        if value is not None and not isinstance(value, str):
            from agno.os.authz.service_account import ServiceAccount

            if isinstance(value, ServiceAccount):
                name = value.name
        if name is not None and (not isinstance(name, str) or not is_valid_service_account_name(name)):
            raise ValueError("Expected a service account name")
        return name

    @model_validator(mode="before")
    @classmethod
    def default_executor(cls, data: Any) -> Any:
        """A Routine with no executor runs on Mini Agent, and auto_accept=True is the default policy."""
        data = _default_executor(data)
        if isinstance(data, dict) and data.get("auto_accept") is True:
            data = {**data, "auto_accept": AutoAccept()}
        return data

    if TYPE_CHECKING:
        # What a type checker is shown: the fields above, and cron_expr, the earlier name of cron.
        def __init__(
            self,
            *,
            name: Any,
            template: Any = None,
            skills: List[RoutineSkill] = ...,
            executor_type: Any = "agent",
            executor_id: Any = MINI_AGENT_ID,
            cron: Any = None,
            timezone: Any = "UTC",
            enabled: Any = True,
            instructions: Any = None,
            auto_accept: Any = False,
            service_account: Optional[Union[str, "ServiceAccount"]] = None,
            cron_expr: Any = None,
        ) -> None: ...

    @model_validator(mode="before")
    @classmethod
    def read_cron_expr(cls, data: Any) -> Any:
        """cron_expr is the earlier name of cron."""
        return _cron_under_one_name(data)

    @property
    def cron_expr(self) -> Optional[str]:
        """The earlier name of cron."""
        return self.cron

    @cron_expr.setter
    def cron_expr(self, value: Optional[str]) -> None:
        self.cron = value

    def model_copy(self, *, update: Optional[Mapping[str, Any]] = None, deep: bool = False) -> "Routine":
        """A copy. ``cron_expr`` in ``update`` is the earlier name of ``cron``."""
        return super().model_copy(update=_cron_under_one_name(dict(update or {})), deep=deep)

    @model_validator(mode="after")
    def validate_schedule(self):
        from agno.scheduler.cron import validate_cron_expr, validate_timezone

        if self.instructions is not None and not self.instructions.strip():
            raise ValueError("Routine instructions must be nonempty")
        if len(self.skills) != len(set(self.skills)):
            raise ValueError("Routine skills must be unique")
        if self.template is None and not self.instructions and not self.skills:
            raise ValueError("Routine instructions are required without a template or skills")
        if self.cron and not validate_cron_expr(self.cron):
            raise ValueError("Invalid cron expression")
        if not validate_timezone(self.timezone):
            raise ValueError("Invalid timezone")
        return self


class Goal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Optional[str] = None
    name: str = Field(min_length=1)
    objective: Optional[str] = None
    user_id: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    sources: List[Source] = Field(default_factory=list)
    routines: List[Routine] = Field(default_factory=list)
    sync_on_deploy: bool = False

    @model_validator(mode="before")
    @classmethod
    def read_purpose(cls, data: Any) -> Any:
        """purpose is the 3.2.0 name of objective."""
        return _renamed(data, "purpose", "objective")

    @property
    def purpose(self) -> Optional[str]:
        """The 3.2.0 name of objective."""
        return self.objective

    @purpose.setter
    def purpose(self, value: Optional[str]) -> None:
        self.objective = value

    def model_copy(self, *, update: Optional[Mapping[str, Any]] = None, deep: bool = False) -> "Goal":
        """A copy. ``purpose`` in ``update`` is the 3.2.0 name of ``objective``."""
        return super().model_copy(update=_renamed(dict(update or {}), "purpose", "objective"), deep=deep)


# The 3.2.0 name of Goal.
Product = Goal


class CompanyDeclarations(BaseModel):
    """Validated YAML declarations; runtime dependencies are supplied in code."""

    model_config = ConfigDict(extra="forbid")
    goals: List[Goal] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def read_products(cls, data: Any) -> Any:
        """products is the 3.2.0 name of goals."""
        return _renamed(data, "products", "goals")

    @property
    def products(self) -> List[Goal]:
        """The 3.2.0 name of goals."""
        return self.goals

    @products.setter
    def products(self, value: List[Goal]) -> None:
        self.goals = value

    def model_copy(self, *, update: Optional[Mapping[str, Any]] = None, deep: bool = False) -> "CompanyDeclarations":
        """A copy. ``products`` in ``update`` is the 3.2.0 name of ``goals``."""
        return super().model_copy(update=_renamed(dict(update or {}), "products", "goals"), deep=deep)


class IntakeProposal(BaseModel):
    """An actionable proposal selected by the reader, not one Task per file."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1)
    brief: str = Field(min_length=1)
    proposal_key: str = Field(min_length=1)
    evidence_links: List[str] = Field(min_length=1)
    evidence_hashes: Dict[str, str] = Field(min_length=1, description="Observed content hash for each selected link")
