"""Goal declarations and runtime settings."""

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Union

from agno.company.declarations import Goal
from agno.company.filesystem import COMPANY_FILESYSTEM_BYTES
from agno.db.base import AsyncBaseDb, BaseDb
from agno.models.base import Model

# The default of cron and cron_expr: the name was left out, which is not the same as given as None.
_NOT_GIVEN: Any = object()


@dataclass(init=False)
class GoalsConfig:
    """Configure Goals. By default, use the AgentOS database and the manager's model."""

    db: Optional[Union[BaseDb, AsyncBaseDb]] = None
    model: Optional[Model] = None
    goals: List["Goal"] = field(default_factory=list)
    acceptance_checks: Dict[str, Callable[[Dict[str, Any], Any], Any]] = field(default_factory=dict)
    automation_history_retention_days: int = 30
    cron: str = "0 * * * *"
    name: str = "Company"
    description: Optional[str] = None
    # The size limit of the Company file system: every file under wiki/, goals/ and tasks/.
    max_filesystem_bytes: int = COMPANY_FILESYSTEM_BYTES
    # The hourly automation deletes records archived longer than this, for good. None keeps them.
    delete_archived_after_days: Optional[int] = None

    def __init__(
        self,
        db: Optional[Union[BaseDb, AsyncBaseDb]] = None,
        model: Optional[Model] = None,
        goals: Optional[List["Goal"]] = None,
        acceptance_checks: Optional[Dict[str, Callable[[Dict[str, Any], Any], Any]]] = None,
        automation_history_retention_days: int = 30,
        cron: str = _NOT_GIVEN,
        name: str = "Company",
        description: Optional[str] = None,
        products: Optional[List["Goal"]] = None,
        *,
        max_filesystem_bytes: int = COMPANY_FILESYSTEM_BYTES,
        delete_archived_after_days: Optional[int] = None,
        cron_expr: str = _NOT_GIVEN,
    ) -> None:
        from agno.scheduler.cron import CRON_NAMES_DIFFER

        # products is the 3.2.0 name of goals. dataclasses.replace(config, products=...) passes the goals
        # of the config it copies along with the new products, so products is used when both are given.
        self.db = db
        self.model = model
        self.goals = products if products is not None else (goals if goals is not None else [])
        self.acceptance_checks = acceptance_checks if acceptance_checks is not None else {}
        self.automation_history_retention_days = automation_history_retention_days
        self.delete_archived_after_days = delete_archived_after_days
        # cron_expr is the earlier name of cron. A name left out is not a name given as None or as the default.
        if cron is not _NOT_GIVEN and cron_expr is not _NOT_GIVEN and cron != cron_expr:
            raise ValueError(CRON_NAMES_DIFFER)
        self.cron = cron if cron is not _NOT_GIVEN else cron_expr if cron_expr is not _NOT_GIVEN else "0 * * * *"
        self.name = name
        self.description = description
        self.max_filesystem_bytes = max_filesystem_bytes
        self.__post_init__()

    @property
    def products(self) -> List["Goal"]:
        """The 3.2.0 name of goals."""
        return self.goals

    @products.setter
    def products(self, value: List["Goal"]) -> None:
        self.goals = value

    @property
    def cron_expr(self) -> str:
        """The earlier name of cron."""
        return self.cron

    @cron_expr.setter
    def cron_expr(self, value: str) -> None:
        self.cron = value

    def __post_init__(self) -> None:
        from agno.db.schemas.company import validate_company_details

        validate_company_details({"name": self.name, "description": self.description})
        if (
            isinstance(self.automation_history_retention_days, bool)
            or not isinstance(self.automation_history_retention_days, int)
            or self.automation_history_retention_days < 1
        ):
            raise ValueError("automation_history_retention_days must be a positive integer")
        if self.delete_archived_after_days is not None and (
            isinstance(self.delete_archived_after_days, bool)
            or not isinstance(self.delete_archived_after_days, int)
            or self.delete_archived_after_days < 0
        ):
            raise ValueError("delete_archived_after_days must be a nonnegative integer or None")
        if not isinstance(self.cron, str) or not self.cron.strip():
            raise ValueError("cron must be a cron expression; cron_expr is its earlier name")
        if (
            isinstance(self.max_filesystem_bytes, bool)
            or not isinstance(self.max_filesystem_bytes, int)
            or self.max_filesystem_bytes < 1
        ):
            raise ValueError("max_filesystem_bytes must be a positive integer")


# Keep existing imports, positional arguments and isinstance checks working.
CompanyConfig = GoalsConfig
