"""Opt-in Company configuration."""

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Union

from agno.company.declarations import Goal
from agno.company.filesystem import COMPANY_FILESYSTEM_BYTES
from agno.db.base import AsyncBaseDb, BaseDb
from agno.models.base import Model


@dataclass(init=False)
class CompanyConfig:
    """Company resources. An omitted database inherits AgentOS.db at assembly."""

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

    def __init__(
        self,
        db: Optional[Union[BaseDb, AsyncBaseDb]] = None,
        model: Optional[Model] = None,
        goals: Optional[List["Goal"]] = None,
        acceptance_checks: Optional[Dict[str, Callable[[Dict[str, Any], Any], Any]]] = None,
        automation_history_retention_days: int = 30,
        cron: str = "0 * * * *",
        name: str = "Company",
        description: Optional[str] = None,
        products: Optional[List["Goal"]] = None,
        *,
        max_filesystem_bytes: int = COMPANY_FILESYSTEM_BYTES,
        cron_expr: Optional[str] = None,
    ) -> None:
        from agno.scheduler.cron import one_cron

        # products is the 3.2.0 name of goals. dataclasses.replace(config, products=...) passes the goals
        # of the config it copies along with the new products, so products is used when both are given.
        self.db = db
        self.model = model
        self.goals = products if products is not None else (goals if goals is not None else [])
        self.acceptance_checks = acceptance_checks if acceptance_checks is not None else {}
        self.automation_history_retention_days = automation_history_retention_days
        # cron_expr is the earlier name of cron. The hourly default of cron counts as not given.
        hourly = "0 * * * *"
        given = one_cron(None if cron == hourly else cron, cron_expr)
        self.cron = hourly if given is None else given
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
        if not isinstance(self.cron, str) or not self.cron.strip():
            raise ValueError("cron must be a cron expression; cron_expr is its earlier name")
        if (
            isinstance(self.max_filesystem_bytes, bool)
            or not isinstance(self.max_filesystem_bytes, int)
            or self.max_filesystem_bytes < 1
        ):
            raise ValueError("max_filesystem_bytes must be a positive integer")
