"""Tokenless workspace identities for deployment-managed work."""

from dataclasses import dataclass
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from agno.db.schemas.service_accounts import ServiceAccount as AccountRecord
from agno.db.schemas.service_accounts import is_valid_service_account_name
from agno.os.authz.role import Role
from agno.utils.log import log_warning


@dataclass(frozen=True)
class ServiceAccount:
    """Declare a workspace account whose live managed role authorizes scheduled work.

    Register it in Authorization(service_accounts=[...]). Creating this object does no I/O.
    Its name can be used in YAML and API requests. No bearer token is issued.
    """

    name: str
    role: Role

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not is_valid_service_account_name(self.name):
            raise ValueError("Invalid service account name")
        if not isinstance(self.role, Role):
            raise TypeError("ServiceAccount.role must be a Role")

    @property
    def _id(self) -> str:
        return str(uuid5(NAMESPACE_URL, f"agno:declared-service-account:{self.name}"))

    async def _provision(self, db: Any) -> None:
        from agno.company.execution import _call
        from agno.db.utils import is_unique_violation

        # Stable ID across workers and restarts, including after the account was revoked.
        if await _call(db, "get_service_account", self._id):
            return
        existing = await _call(db, "get_service_account_by_name", self.name, include_revoked=True)
        if existing and existing["id"] == self._id:
            return
        conflict = (
            f"Declared service account {self.name!r} is unavailable because another identity owns the name. "
            "Choose a new deployment account name."
        )
        if existing:
            log_warning(conflict)
            return
        record = AccountRecord(
            id=self._id,
            name=self.name,
            token_prefix="internal",
            token_hash=f"internal:{self._id}",
            created_by="deployment",
        )
        try:
            await _call(db, "create_service_account", record.to_dict())
        except Exception as exc:
            if not is_unique_violation(exc):
                raise
            if not await _call(db, "get_service_account", self._id):
                if not await _call(db, "get_service_account_by_name", self.name, include_revoked=True):
                    raise
                log_warning(conflict)

    async def _status(self, db: Any) -> str:
        from agno.company.execution import _call

        row = await _call(db, "get_service_account", self._id)
        if not row or row["name"] != self.name:
            return "unavailable"
        if row["revoked_at"] is not None:
            return "revoked"
        if AccountRecord.from_dict(row).is_expired():
            return "expired"
        return "active"

    async def _require_active(self, db: Any) -> None:
        status = await self._status(db)
        if status != "active":
            raise PermissionError(f"Routine service account {self.name!r} is {status}")
