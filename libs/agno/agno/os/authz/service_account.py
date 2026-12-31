"""Deployment-managed workspace identities."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, List, Optional
from uuid import NAMESPACE_URL, uuid5

from agno.db.schemas.service_accounts import PENDING_SCHEDULER_PREFIX, is_valid_service_account_name
from agno.db.schemas.service_accounts import ServiceAccount as AccountRecord
from agno.os.authz.role import Role
from agno.utils.log import log_warning

if TYPE_CHECKING:
    from agno.os.authz.provider import AuthorizationProvider


@dataclass(frozen=True)
class ServiceAccount:
    """Declare a workspace account whose live managed role authorizes scheduled work.

    Register it in Authorization(service_accounts=[...]). Creating this object does no I/O.
    Its name can be used in YAML and API requests. An administrator can issue credentials separately through the service accounts API.
    """

    _created_by: ClassVar[str] = "deployment"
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

    async def _provision(self, db: Any, *, token_prefix: str = "internal") -> bool:
        from agno.company.execution import _call
        from agno.db.utils import is_unique_violation

        # Stable ID across workers and restarts, including after the account was revoked.
        if await _call(db, "get_service_account", self._id):
            return False
        existing = await _call(db, "get_service_account_by_name", self.name, include_revoked=True)
        if existing and existing["id"] == self._id:
            return False
        conflict = (
            f"Declared service account {self.name!r} is unavailable because another identity owns the name. "
            "Choose a new deployment account name."
        )
        if existing:
            log_warning(conflict)
            return False
        record = AccountRecord(
            id=self._id,
            name=self.name,
            token_prefix=token_prefix,
            token_hash=f"internal:{self._id}",
            created_by=self._created_by,
        )
        try:
            await _call(db, "create_service_account", record.to_dict())
            return True
        except Exception as exc:
            if not is_unique_violation(exc):
                raise
            if not await _call(db, "get_service_account", self._id):
                if not await _call(db, "get_service_account_by_name", self.name, include_revoked=True):
                    raise
                log_warning(conflict)
            return False

    async def _status(self, db: Any) -> str:
        from agno.company.execution import _call

        row = await _call(db, "get_service_account", self._id)
        if (
            not row
            or row["name"] != self.name
            or (self._created_by != "deployment" and row["created_by"] != self._created_by)
        ):
            return "unavailable"
        if row["revoked_at"] is not None:
            return "revoked"
        if row.get("role_id") and row["role_id"] != self.role.id:
            return "unavailable"
        # Pre-migration tables encoded retirement in managed_by.
        if (
            row.get("disabled_at") is not None
            or row.get("retired_at") is not None
            or row.get("managed_by") == "retired"
        ):
            return "disabled"
        if row["token_prefix"] == PENDING_SCHEDULER_PREFIX:
            return "unavailable"
        if AccountRecord.from_dict(row).is_expired():
            return "expired"
        return "active"

    async def _require_active(self, db: Any) -> None:
        status = await self._status(db)
        if status != "active":
            raise PermissionError(f"Service account {self.name!r} is {status}")

    async def _allows_scopes(
        self,
        provider: "AuthorizationProvider",
        scopes: List[str],
        resource_type: Optional[str] = None,
        resource_id: Optional[str] = None,
    ) -> bool:
        from agno.os.authz.provider import AuthorizationContext
        from agno.os.service_accounts import get_principal

        context = AuthorizationContext(
            principal_id=get_principal(self.name),
            roles=[self.role.id],
            resource_type=resource_type,
            resource_id=resource_id,
        )
        return bool(scopes) and await provider.aauthorize_route(context, scopes)

    async def _require_dispatch(
        self,
        db: Any,
        provider: "AuthorizationProvider",
        scopes: List[str],
        resource_type: Optional[str] = None,
        resource_id: Optional[str] = None,
    ) -> None:
        await self._require_active(db)
        if not await self._allows_scopes(provider, scopes, resource_type, resource_id):
            target = f"{resource_type}/{resource_id}" if resource_id else ", ".join(scopes)
            raise PermissionError(
                f"Scheduler service account {self.name!r} lacks permission for {target or 'unmapped route'}"
            )


class _DefaultSchedulerAccount(ServiceAccount):
    # A deployment may already have declared a different account under the default name.
    _created_by = "deployment:scheduler"
