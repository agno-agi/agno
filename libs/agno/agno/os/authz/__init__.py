"""Pluggable authorization providers for AgentOS.

The ``AuthorizationProvider`` interface is the seam between AgentOS's request
handling and the logic that decides "can this principal do this action on this
resource". The built-in :class:`ScopeAuthorizationProvider` implements the
existing JWT-scope RBAC with zero external dependencies, so the default
behaviour is unchanged.

Customers who need a richer model (relationship-based / ReBAC, attribute-based,
or an external engine such as OpenFGA, SpiceDB or Cerbos) implement the same
interface and pass it via ``Authorization(authorization_provider=...)``.

Managed roles (runtime-editable RBAC) are backed by agno's own
:class:`NativePolicyEngine` behind the swappable :class:`PolicyEngine` port — no
third-party policy engine in the default path. A role is a :class:`Role`, usually built
from the scope lists ``READ``, ``RUN`` and ``PLATFORM``.
"""

from agno.db.schemas.service_accounts import ServiceAccountType
from agno.os.authz.audit import AuditEvent, AuditSink
from agno.os.authz.authorization import Authorization
from agno.os.authz.engine import PolicyEngine
from agno.os.authz.fga import FGAAuthorizationProvider, FGAClient
from agno.os.authz.provider import AuthorizationContext, AuthorizationProvider
from agno.os.authz.role import PLATFORM, READ, ROUTINES, RUN, SCHEDULER, Role
from agno.os.authz.scope_provider import ScopeAuthorizationProvider
from agno.os.authz.service_account import ServiceAccount
from agno.os.authz.user_directory import UserDirectory

__all__ = [
    # The Authorization object: verification + roles + users + audit + admin API, wired into AgentOS.
    "Authorization",
    "AuthorizationContext",
    "AuthorizationProvider",
    "ScopeAuthorizationProvider",
    "UserDirectory",
    # Roles as objects, and the scope lists they are built from.
    "Role",
    "READ",
    "RUN",
    "PLATFORM",
    "ROUTINES",
    "SCHEDULER",
    "ServiceAccount",
    "ServiceAccountType",
    "PolicyEngine",
    # Fine-grained / relationship-based authz (ReBAC). The provider + port are
    # dependency-free; the OpenFGA adapter (OpenFGAClient) lives behind agno[fga].
    "FGAAuthorizationProvider",
    "FGAClient",
    "AuditEvent",
    "AuditSink",
]
