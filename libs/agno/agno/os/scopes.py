"""AgentOS RBAC Scopes

This module defines all available permission scopes for AgentOS RBAC (Role-Based Access Control).

Scope Format:
- Global resource scopes: `resource:action`
- Per-resource scopes: `resource:<resource-id>:action`
- Wildcards: `resource:*:action` for any resource

The AgentOS ID is verified via the JWT `aud` (audience) claim.

Examples:
- `config:read` - Read OS configuration
- `agents:read` - List all agents
- `agents:web-agent:read` - Read specific agent
- `agents:web-agent:run` - Run specific agent
- `agents:*:run` - Run any agent (wildcard)
- `agent_os:admin` - Full access to everything

Built-in components:
- Super Agent and its helpers (see `MANAGER_RESOURCES`) are never reached by a wildcard or a
  type-wide scope. `teams:run` and `teams:*:run` run every team but Super Agent; only
  `teams:superagent:run` or `agent_os:admin` runs it.

Backwards compatibility:
- Legacy ``system:*`` scopes are accepted as aliases for ``config:*`` so tokens
  issued before the rename continue to work. Prefer ``config:*`` in new tokens.
- Legacy ``products:*`` scopes are accepted as aliases for ``goals:*`` in the same way:
  a Company Goal was a Product in agno 3.2. The two names are one permission.
"""

import fnmatch
import re
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from typing import Any, Collection, Dict, FrozenSet, Iterable, List, Optional, Set, Tuple

from agno.utils.log import log_debug, log_warning

# Legacy resource name aliases — keep tokens issued before a rename working.
# Keys are the legacy resource names, values are the current names.
LEGACY_RESOURCE_ALIASES: Dict[str, str] = {
    "system": "config",
    "products": "goals",
}


@lru_cache(maxsize=1)
def _built_in_resources() -> FrozenSet[str]:
    """The built-in components as policy resources, ``type/id``. Read from the one list of them."""
    from agno.registry._reserved import MANAGER_RESOURCES

    return frozenset(MANAGER_RESOURCES.values())


def is_built_in(resource_type: Optional[str], resource_id: Optional[str]) -> bool:
    """Whether this is a built-in component: Super Agent or one of its helpers.

    A wildcard or type-wide grant never reaches one. It is granted by its own scope
    (``teams:superagent:run``) or by the admin scope, so that being able to run every team does
    not mean being able to run Super Agent."""
    return bool(resource_type and resource_id) and f"{resource_type}/{resource_id}" in _built_in_resources()


def built_in_ids(resource_type: str) -> Set[str]:
    """The ids of the built-in components of one type."""
    prefix = f"{resource_type}/"
    return {resource[len(prefix) :] for resource in _built_in_resources() if resource.startswith(prefix)}


def accessible_ids_cover(
    resource_type: Optional[str], resource_id: Optional[str], accessible_ids: Collection[str]
) -> bool:
    """Whether a set of accessible ids covers one resource.

    The set is what ``get_accessible_resource_ids`` or a provider's ``accessible_resource_ids``
    returns. ``"*"`` in it stands for every resource of the type that is not built in; a built-in
    component is covered only when its own id is in the set."""
    if resource_id in accessible_ids:
        return True
    return "*" in accessible_ids and not is_built_in(resource_type, resource_id)


# Route paths that were renamed, by their old prefix. A scope mapping written for the old path
# also guards the route under its current path. Without it the route has no mapping, and a
# route with no mapping is open to any authenticated caller.
RENAMED_ROUTE_PREFIXES: Dict[str, str] = {
    "/company/products": "/company/goals",
}


def _under_prefix(path: str, prefix: str) -> bool:
    """Whether ``path`` starts with ``prefix``, ending at a segment or at a wildcard that continues it."""
    return path.startswith(prefix) and path[len(prefix) : len(prefix) + 1] in ("", "/", "*", "?", "[", "{")


def without_renamed_defaults(
    defaults: Dict[str, List[str]], scope_mappings: Dict[str, List[str]]
) -> Dict[str, List[str]]:
    """``defaults`` without each current-path mapping that a mapping in ``scope_mappings`` overrides under its old path.

    The caller's old-path mapping then guards the route, as it overrode the default before the rename.
    """
    dropped = set()
    for key in scope_mappings:
        method, _, path = key.partition(" ")
        for old, new in RENAMED_ROUTE_PREFIXES.items():
            current = f"{method} {new}{path[len(old) :]}"
            if _under_prefix(path, old) and current not in scope_mappings:
                dropped.add(current)
    return {key: scopes for key, scopes in defaults.items() if key not in dropped}


class AgentOSScope(str, Enum):
    """
    Enum of all available AgentOS permission scopes.

    Special Scopes:
    - ADMIN: Grants full access to all endpoints (agent_os:admin)

    Scope format:

    Global Resource Scopes:
    - config:read - OS configuration and model information (legacy alias: system:read)
    - config:write - Administrative writes such as database migrations (legacy alias: system:write)
    - registry:read - Read the code-defined registry (tools, models, databases, etc.)
    - agents:read - List all agents
    - teams:read - List all teams
    - workflows:read - List all workflows
    - sessions:read - View session data
    - sessions:write - Create and update sessions
    - sessions:delete - Delete sessions
    - memories:read - View memories
    - memories:write - Create and update memories
    - memories:delete - Delete memories
    - learnings:read - View learnings
    - learnings:write - Create and update learnings
    - learnings:delete - Delete learnings
    - knowledge:read - View and search knowledge
    - knowledge:write - Add and update knowledge
    - knowledge:delete - Delete knowledge
    - knowledge:<id>:refresh - Start, inspect and cancel own refreshes
    - knowledge:<id>:read - Inspect all refreshes. Combine with refresh to cancel any of them.
    - knowledge:<id>:force - Allow a drop below half the published page count
    - knowledge:<id>:reindex - Regenerate embeddings
    - filesystem:read - Browse, read and search AgentOS and agent filesystems
    - metrics:read - View metrics
    - metrics:write - Refresh metrics
    - evals:read - View evaluation runs
    - evals:write - Create and update evaluation runs
    - evals:delete - Delete evaluation runs
    - traces:read - View traces and trace statistics
    - service_accounts:read - List service accounts
    - service_accounts:write - Mint service account tokens
    - service_accounts:delete - Revoke service account tokens

    Per-Resource Scopes (with resource ID):
    - agents:<agent-id>:read - Read specific agent
    - agents:<agent-id>:run - Run specific agent
    - teams:<team-id>:read - Read specific team
    - teams:<team-id>:run - Run specific team
    - workflows:<workflow-id>:read - Read specific workflow
    - workflows:<workflow-id>:run - Run specific workflow

    Wildcards:
    - agents:*:run - Run any agent
    - teams:*:run - Run any team
    """

    # Special scopes
    ADMIN = "agent_os:admin"


@dataclass
class ParsedScope:
    """Represents a parsed scope with its components."""

    raw: str
    scope_type: str  # "admin", "global", "per_resource", or "unknown"
    resource: Optional[str] = None
    resource_id: Optional[str] = None
    action: Optional[str] = None
    is_wildcard_resource: bool = False

    @property
    def is_global_resource_scope(self) -> bool:
        """Check if this scope targets all resources of a type (no resource_id)."""
        return self.scope_type == "global"

    @property
    def is_per_resource_scope(self) -> bool:
        """Check if this scope targets a specific resource (has resource_id)."""
        return self.scope_type == "per_resource"


def parse_scope(scope: str, admin_scope: Optional[str] = None) -> ParsedScope:
    """
    Parse a scope string into its components.

    Args:
        scope: The scope string to parse
        admin_scope: The scope string that grants admin access (default: "agent_os:admin")

    Returns:
        ParsedScope object with parsed components

    Examples:
        >>> parse_scope("agent_os:admin")
        ParsedScope(raw="agent_os:admin", scope_type="admin")

        >>> parse_scope("system:read")
        ParsedScope(raw="system:read", scope_type="global", resource="system", action="read")

        >>> parse_scope("agents:web-agent:read")
        ParsedScope(raw="...", scope_type="per_resource", resource="agents", resource_id="web-agent", action="read")

        >>> parse_scope("agents:*:run")
        ParsedScope(raw="...", scope_type="per_resource", resource="agents", resource_id="*", action="run", is_wildcard_resource=True)
    """
    effective_admin_scope = admin_scope or AgentOSScope.ADMIN.value
    if scope == effective_admin_scope:
        return ParsedScope(raw=scope, scope_type="admin")

    parts = scope.split(":")

    # Global resource scope: resource:action (2 parts)
    if len(parts) == 2:
        resource = LEGACY_RESOURCE_ALIASES.get(parts[0], parts[0])
        return ParsedScope(
            raw=scope,
            scope_type="global",
            resource=resource,
            action=parts[1],
        )

    # Per-resource scope: resource:<resource-id>:action (3 parts)
    if len(parts) == 3:
        resource_id = parts[1]
        is_wildcard_resource = resource_id == "*"
        resource = LEGACY_RESOURCE_ALIASES.get(parts[0], parts[0])

        return ParsedScope(
            raw=scope,
            scope_type="per_resource",
            resource=resource,
            resource_id=resource_id,
            action=parts[2],
            is_wildcard_resource=is_wildcard_resource,
        )

    # Invalid format
    return ParsedScope(raw=scope, scope_type="unknown")


def split_scope(raw: str) -> Tuple[str, Optional[str], str]:
    """Split a scope string into its wire-format parts: (namespace, sub_namespace, permission).

    This is the parse behind the ``{raw, namespace, sub_namespace, permission}`` payload
    shape shared by every scope-bearing management API (service accounts, RBAC governance),
    so all surfaces render a scope identically for UIs. Legacy namespaces are mapped the
    same way :func:`parse_scope` maps them for enforcement (``system:read`` renders under
    ``config``), so the wire shape never misrepresents the effective permission; ``raw``
    keeps the original string.

        ``agents:read``    -> ("agents", None, "read")
        ``agents:*:run``   -> ("agents", "*", "run")
        ``system:read``    -> ("config", None, "read")
        ``agent_os:admin`` -> ("agent_os", None, "admin")
    """
    parts = raw.split(":")
    if len(parts) == 2:
        return LEGACY_RESOURCE_ALIASES.get(parts[0], parts[0]), None, parts[1]
    if len(parts) >= 3:
        return LEGACY_RESOURCE_ALIASES.get(parts[0], parts[0]), ":".join(parts[1:-1]), parts[-1]
    return (parts[0] if parts else "unknown"), None, "unknown"


def matches_scope(
    user_scope: ParsedScope,
    required_scope: ParsedScope,
    resource_id: Optional[str] = None,
) -> bool:
    """
    Check if a user's scope matches a required scope.

    Args:
        user_scope: The user's parsed scope
        required_scope: The required parsed scope
        resource_id: The specific resource ID being accessed

    Returns:
        True if the user's scope satisfies the required scope

    Examples:
        >>> user = parse_scope("system:read")
        >>> required = parse_scope("system:read")
        >>> matches_scope(user, required)
        True

        >>> user = parse_scope("agents:web-agent:run")
        >>> required = parse_scope("agents:<id>:run")
        >>> matches_scope(user, required, resource_id="web-agent")
        True

        >>> user = parse_scope("agents:*:run")
        >>> required = parse_scope("agents:<id>:run")
        >>> matches_scope(user, required, resource_id="web-agent")
        True
    """
    # Admin always matches
    if user_scope.scope_type == "admin":
        return True

    # Unknown scopes don't match anything
    if user_scope.scope_type == "unknown" or required_scope.scope_type == "unknown":
        return False

    # Resource type must match
    if user_scope.resource != required_scope.resource:
        return False

    # Action must match
    if user_scope.action != required_scope.action:
        return False

    # If required scope has a resource_id, check it
    if required_scope.resource_id:
        # The component asked about: the one the request names, else the one the required scope
        # itself names (a route with no id in its path, mapped to one component's scope)
        target_id = resource_id
        if target_id is None and not required_scope.is_wildcard_resource:
            target_id = required_scope.resource_id
        # User has wildcard resource access, or global resource access (no resource_id in user
        # scope). Neither reaches a built-in component: only its own scope does.
        if user_scope.is_wildcard_resource or not user_scope.resource_id:
            return not is_built_in(user_scope.resource, target_id)
        # User has specific resource access - must match
        return user_scope.resource_id == target_id

    # Required scope is global (no resource_id), user scope matches if:
    # - User has global scope (no resource_id), OR
    # - User has wildcard resource scope
    return not user_scope.resource_id or user_scope.is_wildcard_resource


def has_required_scopes(
    user_scopes: List[str],
    required_scopes: List[str],
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    admin_scope: Optional[str] = None,
) -> bool:
    """
    Check if user has all required scopes.

    Args:
        user_scopes: List of scope strings the user has
        required_scopes: List of scope strings required
        resource_type: Type of resource being accessed ("agents", "teams", "workflows")
        resource_id: Specific resource ID being accessed
        admin_scope: The scope string that grants admin access (default: "agent_os:admin")

    Returns:
        True if user has all required scopes

    Examples:
        >>> has_required_scopes(
        ...     ["agents:read"],
        ...     ["agents:read"],
        ... )
        True

        >>> has_required_scopes(
        ...     ["agents:web-agent:run"],
        ...     ["agents:run"],
        ...     resource_type="agents",
        ...     resource_id="web-agent"
        ... )
        True

        >>> has_required_scopes(
        ...     ["agents:*:run"],
        ...     ["agents:run"],
        ...     resource_type="agents",
        ...     resource_id="any-agent"
        ... )
        True
    """
    if not required_scopes:
        return True

    # The resource type is part of what is required, so a legacy name reads as the current one,
    # the same as in a scope.
    if resource_type is not None:
        resource_type = LEGACY_RESOURCE_ALIASES.get(resource_type, resource_type)

    # Parse user scopes once
    parsed_user_scopes = [parse_scope(scope, admin_scope=admin_scope) for scope in user_scopes]

    # Check for admin scope
    if any(s.scope_type == "admin" for s in parsed_user_scopes):
        return True

    # Check each required scope
    for required_scope_str in required_scopes:
        parts = required_scope_str.split(":")
        if len(parts) == 2:
            resource, action = parts
            # Build the required scope based on context. The per-resource rewrite applies only
            # when the required scope is about the path's own family: a route under
            # /agents/{id} that requires a scope from another family (say ``sessions:read``)
            # must be checked as written, or a caller holding ``agents:<id>:read`` would
            # satisfy a ``sessions:read`` requirement they never held.
            if resource_id and resource_type and LEGACY_RESOURCE_ALIASES.get(resource, resource) == resource_type:
                # Per-resource scope required
                full_required_scope = f"{resource_type}:<resource-id>:{action}"
            else:
                # Global resource scope required
                full_required_scope = required_scope_str

            required = parse_scope(full_required_scope, admin_scope=admin_scope)
        else:
            required = parse_scope(required_scope_str, admin_scope=admin_scope)

        scope_matched = False
        for user_scope in parsed_user_scopes:
            if matches_scope(user_scope, required, resource_id=resource_id):
                scope_matched = True
                break

        if not scope_matched:
            return False

    return True


def get_accessible_resource_ids(
    user_scopes: List[str],
    resource_type: str,
    admin_scope: Optional[str] = None,
    action: Optional[str] = None,
) -> Set[str]:
    """
    Get the set of resource IDs the user has access to.

    Args:
        user_scopes: List of scope strings the user has
        resource_type: Type of resource ("agents", "teams", "workflows")
        admin_scope: The scope string that grants admin access (default: "agent_os:admin")
        action: If provided, only consider scopes matching this action (e.g. "run", "read").
                If None, considers scopes with any action (backwards compatible for list filtering).

    Returns:
        Set of resource IDs the user can access. ``"*"`` in the set stands for every resource
        of the type that is not a built-in component; a built-in is in the set by its own id.
        Test one resource against the set with :func:`accessible_ids_cover`.

    Examples:
        >>> get_accessible_resource_ids(
        ...     ["agents:agent-1:read", "agents:agent-2:read"],
        ...     "agents"
        ... )
        {'agent-1', 'agent-2'}

        >>> get_accessible_resource_ids(["agents:*:read"], "agents")
        {'*'}

        >>> get_accessible_resource_ids(["teams:read", "teams:superagent:read"], "teams")
        {'*', 'superagent'}

        >>> get_accessible_resource_ids(["agent_os:admin"], "teams")
        {'*', 'superagent'}

        >>> get_accessible_resource_ids(
        ...     ["agents:agent-1:read"],
        ...     "agents",
        ...     action="run"
        ... )
        set()
    """
    # Actions to match — if action is specified, only match that; otherwise match read/run (legacy)
    allowed_actions = [action] if action else ["read", "run"]
    # A legacy name for the resource type reads as the current one, the same as in a scope.
    resource_type = LEGACY_RESOURCE_ALIASES.get(resource_type, resource_type)

    accessible_ids: Set[str] = set()
    for scope in (parse_scope(scope, admin_scope=admin_scope) for scope in user_scopes):
        if scope.scope_type == "admin":
            # Admin reaches everything, the built-in components included
            return {"*", *built_in_ids(resource_type)}
        if scope.resource != resource_type or scope.action not in allowed_actions:
            continue
        if not scope.resource_id or scope.is_wildcard_resource:
            # A global or wildcard scope: every resource of the type that is not built in
            accessible_ids.add("*")
        else:
            accessible_ids.add(scope.resource_id)

    return accessible_ids


def get_default_scope_mappings(*, company: bool = False) -> Dict[str, List[str]]:
    """
    Get default scope mappings for AgentOS endpoints.

    Returns a dictionary mapping route patterns (with HTTP methods) to required scope templates.
    Format: "METHOD /path/pattern": ["resource:action"]
    """
    mappings: Dict[str, List[str]] = {
        # Config endpoints (legacy scope: system:read)
        "GET /config": ["config:read"],
        "GET /models": ["config:read"],
        # Agent endpoints
        "GET /agents": ["agents:read"],
        "GET /agents/*": ["agents:read"],
        "POST /agents": ["agents:write"],
        "PATCH /agents/*": ["agents:write"],
        "DELETE /agents/*": ["agents:delete"],
        "POST /agents/*/runs": ["agents:run"],
        "POST /agents/*/runs/*/continue": ["agents:run"],
        "POST /agents/*/runs/*/cancel": ["agents:run"],
        "POST /agents/*/runs/*/edit": ["agents:run"],
        # Team endpoints
        "GET /teams": ["teams:read"],
        "GET /teams/*": ["teams:read"],
        "POST /teams": ["teams:write"],
        "PATCH /teams/*": ["teams:write"],
        "DELETE /teams/*": ["teams:delete"],
        "POST /teams/*/runs": ["teams:run"],
        "POST /teams/*/runs/*/continue": ["teams:run"],
        "POST /teams/*/runs/*/cancel": ["teams:run"],
        "POST /teams/*/runs/*/edit": ["teams:run"],
        # Workflow endpoints
        "GET /workflows": ["workflows:read"],
        "GET /workflows/*": ["workflows:read"],
        "POST /workflows": ["workflows:write"],
        "PATCH /workflows/*": ["workflows:write"],
        "DELETE /workflows/*": ["workflows:delete"],
        "POST /workflows/*/runs": ["workflows:run"],
        "POST /workflows/*/runs/*/continue": ["workflows:run"],
        "POST /workflows/*/runs/*/cancel": ["workflows:run"],
        "POST /workflows/*/runs/*/edit": ["workflows:run"],
        # Session endpoints
        "GET /sessions": ["sessions:read"],
        "GET /sessions/*": ["sessions:read"],
        "POST /sessions": ["sessions:write"],
        "POST /sessions/search": ["sessions:read"],
        "POST /sessions/*/rename": ["sessions:write"],
        "PATCH /sessions/*": ["sessions:write"],
        "DELETE /sessions": ["sessions:delete"],
        "DELETE /sessions/*": ["sessions:delete"],
        # Memory endpoints
        "GET /memories": ["memories:read"],
        "GET /memories/*": ["memories:read"],
        "GET /memory_topics": ["memories:read"],
        "GET /user_memory_stats": ["memories:read"],
        "POST /memories": ["memories:write"],
        "PATCH /memories/*": ["memories:write"],
        "DELETE /memories": ["memories:delete"],
        "DELETE /memories/*": ["memories:delete"],
        "POST /optimize-memories": ["memories:write"],
        # Learning endpoints
        "GET /learnings": ["learnings:read"],
        "GET /learnings/*": ["learnings:read"],
        "POST /learnings": ["learnings:write"],
        "PATCH /learnings/*": ["learnings:write"],
        "DELETE /learnings/*": ["learnings:delete"],
        # Knowledge endpoints
        "GET /knowledge/content": ["knowledge:read"],
        "GET /knowledge/content/*": ["knowledge:read"],
        "GET /knowledge/config": ["knowledge:read"],
        "POST /knowledge/content": ["knowledge:write"],
        "POST /knowledge/content/*/refresh": ["knowledge:write"],
        "PATCH /knowledge/content/*": ["knowledge:write"],
        "POST /knowledge/search": ["knowledge:read"],
        "DELETE /knowledge/content": ["knowledge:delete"],
        "DELETE /knowledge/content/*": ["knowledge:delete"],
        # Metrics endpoints
        "GET /metrics": ["metrics:read"],
        "POST /metrics/refresh": ["metrics:write"],
        "GET /metrics/refresh/status": ["metrics:read"],
        "GET /os/metrics/sessions": ["metrics:read"],
        "GET /os/metrics/tokens": ["metrics:read"],
        "GET /os/metrics/users": ["metrics:read"],
        "GET /os/metrics/models": ["metrics:read"],
        "GET /os/metrics/runs": ["metrics:read"],
        "GET /os/metrics/latency": ["metrics:read"],
        "POST /os/metrics/refresh": ["metrics:write"],
        "GET /os/metrics/refresh/status": ["metrics:read"],
        # Evaluation endpoints
        "GET /eval-runs": ["evals:read"],
        "GET /eval-runs/*/comparison": ["evals:read"],
        "GET /eval-runs/*": ["evals:read"],
        "POST /eval-runs": ["evals:write"],
        "PATCH /eval-runs/*": ["evals:write"],
        "POST /eval-runs/*/cancel": ["evals:write"],
        "DELETE /eval-runs": ["evals:delete"],
        "GET /eval-suites": ["evals:read"],
        "GET /eval-suites/*": ["evals:read"],
        "POST /eval-suites": ["evals:write"],
        "POST /eval-suites/*/runs": ["evals:write"],
        # Trace endpoints
        "GET /traces": ["traces:read"],
        "GET /traces/*": ["traces:read"],
        "GET /trace_session_stats": ["traces:read"],
        # Service account endpoints
        "POST /service-accounts": ["service_accounts:write"],
        "GET /service-accounts": ["service_accounts:read"],
        "GET /service-accounts/*": ["service_accounts:read"],
        "PATCH /service-accounts/*": ["service_accounts:write"],
        "POST /service-accounts/*": ["service_accounts:write"],
        "DELETE /service-accounts/*": ["service_accounts:delete"],
        # Schedule endpoints
        "GET /schedules": ["schedules:read"],
        "GET /schedules/*": ["schedules:read"],
        "POST /schedules": ["schedules:write"],
        "PATCH /schedules/*": ["schedules:write"],
        "DELETE /schedules/*": ["schedules:delete"],
        "POST /schedules/*/enable": ["schedules:write"],
        "POST /schedules/*/disable": ["schedules:write"],
        "POST /schedules/*/trigger": ["schedules:write"],
        "GET /schedules/*/runs": ["schedules:read"],
        "GET /schedules/*/runs/*": ["schedules:read"],
        # Approval endpoints
        "GET /approvals": ["approvals:read"],
        "GET /approvals/count": ["approvals:read"],
        "GET /approvals/*": ["approvals:read"],
        "GET /approvals/*/status": ["approvals:read"],
        "POST /approvals/*/resolve": ["approvals:write"],
        "DELETE /approvals/*": ["approvals:delete"],
        # Trace search
        "POST /traces/search": ["traces:read"],
        # Database migration endpoints (admin-only operations, legacy scope: system:write)
        "POST /databases/all/migrate": ["config:write"],
        "POST /databases/*/migrate": ["config:write"],
        # Additional knowledge endpoints
        "POST /knowledge/remote-content": ["knowledge:write"],
        "GET /knowledge/*/sources": ["knowledge:read"],
        "GET /knowledge/*/sources/*/files": ["knowledge:read"],
        # Filesystem browser (read-only). Filesystems declared on the AgentOS need
        # only this scope; agent-held ones are further limited to the agents the
        # caller may read. The router asks for wiki:read too on the Company
        # filesystem, and tasks:read under its tasks/.
        "GET /filesystem/*": ["filesystem:read"],
        # Registry (read-only)
        "GET /registry": ["registry:read"],
        # Component endpoints (Studio)
        "GET /components": ["components:read"],
        "GET /components/*": ["components:read"],
        "POST /components": ["components:write"],
        "PATCH /components/*": ["components:write"],
        "DELETE /components/*": ["components:delete"],
        "POST /components/*/restore": ["components:delete"],
        "GET /components/*/configs": ["components:read"],
        "GET /components/*/configs/*": ["components:read"],
        "GET /components/*/configs/current": ["components:read"],
        "POST /components/*/configs": ["components:write"],
        "PATCH /components/*/configs/*": ["components:write"],
        "DELETE /components/*/configs/*": ["components:delete"],
        "POST /components/*/configs/*/set-current": ["components:write"],
    }
    if company:
        mappings.update(
            {
                # Company playbook and learning-decision endpoints. Keep nested
                # wiki routes before goals/*: matching is first-match and *
                # spans slashes, so the generic Goal pattern also matches wiki.
                "GET /company/goals/*/findings": ["findings:read"],
                "GET /company/findings": ["findings:read"],
                "POST /company/findings/acknowledge": ["findings:read", "findings:write"],
                "GET /company/findings/*": ["findings:read"],
                "POST /company/findings/*/acknowledge": ["findings:read", "findings:write"],
                "POST /company/goals/*/findings/acknowledge": ["findings:read", "findings:write"],
                "GET /company/goals/*/wiki": ["wiki:read"],
                "GET /company/goals/*/wiki/*": ["wiki:read"],
                "PUT /company/goals/*/wiki/*": ["wiki:write"],
                "GET /company/details": ["company:read"],
                "GET /company/details/access": ["company:read"],
                "PATCH /company/details": ["company:write"],
                "GET /company/wiki": ["wiki:read"],
                "GET /company/wiki/*": ["wiki:read"],
                "PUT /company/wiki/*": ["wiki:write"],
                "GET /company/decisions": ["decisions:read"],
                "POST /company/decisions": ["decisions:write"],
                # Company Goal endpoints
                # Company Sources, scheduler-backed Routines and first-Goal setup.
                "GET /company/sources": ["sources:read"],
                "POST /company/sources": ["sources:write"],
                "PATCH /company/sources/*": ["sources:write"],
                "DELETE /company/sources/*": ["sources:delete"],
                "POST /company/sources/*/restore": ["sources:delete"],
                "GET /company/routines": ["routines:read"],
                "GET /company/routines/*/runs": ["routines:read", "schedules:read"],
                "GET /company/routines/*": ["routines:read"],
                "POST /company/routines/*/trigger": ["routines:write", "schedules:write"],
                "POST /company/routines": ["routines:write", "schedules:write"],
                "PATCH /company/routines/*": ["routines:write", "schedules:write"],
                "POST /company/routines/*/pause": ["routines:write", "schedules:write"],
                "POST /company/routines/*/resume": ["routines:write", "schedules:write"],
                "POST /company/routines/*/cancel": ["routines:write", "schedules:write"],
                "POST /company/routines/*/archive": ["routines:delete", "schedules:delete"],
                "DELETE /company/routines/*": ["agent_os:admin"],
                "POST /company/routines/*/restore": ["routines:delete", "schedules:delete"],
                "POST /company/setup": ["goals:write"],
                "GET /company/goals": ["goals:read"],
                "GET /company/goals/*": ["goals:read"],
                "POST /company/goals": ["goals:write"],
                "PATCH /company/goals/*": ["goals:write"],
                "DELETE /company/goals/*": ["goals:delete"],
                "POST /company/goals/*/restore": ["goals:delete"],
                # Company Project endpoints
                "GET /company/projects": ["projects:read"],
                "GET /company/projects/*": ["projects:read"],
                "POST /company/projects": ["projects:write"],
                "PATCH /company/projects/*": ["projects:write"],
                "DELETE /company/projects/*": ["projects:delete"],
                "POST /company/projects/*/restore": ["projects:delete"],
                "POST /company/projects/*/transitions": ["projects:write"],
                # Company Task endpoints. A Task's files ask for wiki:read too, as reading them in chat does.
                # Their rows come before tasks/*, which also matches them and asks for less.
                "GET /company/tasks/*/files": ["tasks:read", "wiki:read"],
                "GET /company/tasks/*/files/*": ["tasks:read", "wiki:read"],
                # A Task's context. The route also asks for the permission that reads what is attached.
                "POST /company/tasks/*/context": ["tasks:write"],
                "DELETE /company/tasks/*/context/*": ["tasks:write"],
                "GET /company/tasks": ["tasks:read"],
                "GET /company/tasks/*": ["tasks:read"],
                "POST /company/tasks": ["tasks:write"],
                "PATCH /company/tasks/*": ["tasks:write"],
                "DELETE /company/tasks/*": ["tasks:delete"],
                "POST /company/tasks/*/restore": ["tasks:delete"],
                "POST /company/tasks/*/transitions": ["tasks:write"],
                # Company execution and attention reuse Task access; executor routes check run permission too.
                "POST /company/tasks/*/runs": ["tasks:write", "wiki:read"],
                "GET /company/runs/*": ["tasks:read"],
                "POST /company/runs/*/cancel": ["tasks:write"],
                "GET /company/attention": ["tasks:read"],
            }
        )
    return mappings


def _first_mapping(scope_mappings: Dict[str, List[str]], method: str, path: str) -> Optional[Tuple[str, List[str]]]:
    """The first mapping that matches ``method`` and ``path``, with its key; an exact key first."""
    # Try the path with and without one trailing newline, as the router's `$` matches both.
    paths = [path, path[:-1]] if path.endswith("\n") else [path]
    for candidate in paths:
        route_key = f"{method} {candidate}"
        if route_key in scope_mappings:
            return route_key, scope_mappings[route_key]

    for pattern, scopes in scope_mappings.items():
        pattern_method, pattern_path = pattern.split(" ", 1)

        if pattern_method != method:
            continue

        # Convert pattern to fnmatch pattern (replace {param} with *)
        # This handles both /agents/* and /agents/{agent_id} style patterns
        normalized_pattern = pattern_path
        if "{" in normalized_pattern:
            normalized_pattern = re.sub(r"\{[^}]+\}", "*", normalized_pattern)

        if any(fnmatch.fnmatch(candidate, normalized_pattern) for candidate in paths):
            return pattern, scopes
    return None


def get_required_scopes_for_route(scope_mappings: Dict[str, List[str]], method: str, path: str) -> List[str]:
    """
    Look up the required scopes for a method and path in a scope-mappings dict.

    For a renamed route, a mapping written for its current path decides. Without one, a mapping
    written for its old path decides, ahead of a broader mapping such as ``GET /company/*``.

    Args:
        scope_mappings: Mapping of "METHOD /path/pattern" to required scope lists
        method: HTTP method (GET, POST, etc.)
        path: Request path

    Returns:
        List of required scopes. Empty list [] means no scopes required (allow access).
        Routes not present in scope_mappings also return [], allowing access.
    """
    scopes = _mapped_scopes(scope_mappings, method, path)
    # A HEAD request without its own mapping is served by the GET handler, so it needs the GET route's scopes.
    if scopes is None and method == "HEAD":
        scopes = _mapped_scopes(scope_mappings, "GET", path)
    return scopes if scopes is not None else []


def _mapped_scopes(scope_mappings: Dict[str, List[str]], method: str, path: str) -> Optional[List[str]]:
    """The scopes mapped for ``method`` and ``path``, or None when no mapping matches."""
    found = _first_mapping(scope_mappings, method, path)
    for old, new in RENAMED_ROUTE_PREFIXES.items():
        if not _under_prefix(path.removesuffix("\n"), new) or (
            found is not None and _under_prefix(found[0].split(" ", 1)[1], new)
        ):
            continue
        legacy = _first_mapping(scope_mappings, method, old + path[len(new) :])
        if legacy is not None and _under_prefix(legacy[0].split(" ", 1)[1], old):
            return legacy[1]
    return found[1] if found is not None else None


def get_resource_context_from_path(path: str) -> Tuple[Optional[str], Optional[str]]:
    """Extract (resource_type, resource_id) from a path like /agents/my-agent/runs."""
    # Anchor to the first path segment to avoid misclassifying paths like
    # /knowledge/agents/sources as "agents" resources. Only /agents, /teams,
    # /workflows (and /a2a/{family}) own the resource type.
    type_match = re.match(r"^/(?:a2a/)?(agents|teams|workflows)(?:/|$)", path)
    if not type_match:
        return None, None

    resource_type = type_match.group(1)

    id_match = re.match(rf"^/(?:a2a/)?{resource_type}/([^/]+)", path)
    if id_match:
        return resource_type, id_match.group(1)

    return resource_type, None


@dataclass
class RouteScopeCheck:
    """Result of checking a caller's scopes against a route's requirements."""

    allowed: bool
    required_scopes: List[str]
    # Set only for listing endpoints where the caller lacks the global scope but may
    # hold per-resource scopes: the endpoint should filter results to these IDs
    # (possibly an empty set) instead of rejecting with 403.
    accessible_resource_ids: Optional[Set[str]] = None
    # Why a denial happened when it was not a plain scope mismatch, recorded on the decision
    # trail: ``provider_error`` when the enforcing provider raised (an FGA outage, an unreachable
    # role database) and the gate failed closed.
    reason: Optional[str] = None


def _check_named_resource_scopes(
    scopes: Collection[str], resource_type: str, resource_id: str, actions: Collection[str]
) -> RouteScopeCheck:
    """Require each action to name the resource explicitly, excluding global and wildcard grants."""
    required = [f"{resource_type}:{resource_id}:{action}" for action in actions]
    allowed = resource_id != "*" and all(scope in scopes for scope in required)
    return RouteScopeCheck(allowed=allowed, required_scopes=required)


def check_route_scopes(
    user_scopes: List[str],
    scope_mappings: Dict[str, List[str]],
    method: str,
    path: str,
    admin_scope: Optional[str] = None,
) -> RouteScopeCheck:
    """
    Check a caller's scopes against the scopes required for a route.

    This is the single RBAC decision used for every credential type (JWTs, the internal
    service token, and service account tokens). Listing endpoints get special handling:
    a caller without the global scope is still allowed through, with
    accessible_resource_ids populated so the endpoint returns a filtered (possibly
    empty) list instead of a 403.
    """
    required_scopes = get_required_scopes_for_route(scope_mappings, method, path)
    if not required_scopes:
        return RouteScopeCheck(allowed=True, required_scopes=required_scopes)

    resource_type, resource_id = get_resource_context_from_path(path)

    allowed = has_required_scopes(
        user_scopes,
        required_scopes,
        resource_type=resource_type,
        resource_id=resource_id,
        admin_scope=admin_scope,
    )

    accessible_resource_ids: Optional[Set[str]] = None
    first_required = required_scopes[0]
    required_family = first_required.split(":", 1)[0] if ":" in first_required else None
    if (
        not allowed
        and method == "GET"
        and not resource_id
        and resource_type
        # Only a genuine listing of THIS resource family gets the filtered-access
        # treatment. Requiring the required-scope family to equal resource_type stops a
        # route that requires a foreign scope (e.g. knowledge:read) from being waved
        # through just because its path was classified as agents/teams/workflows.
        and required_family == resource_type
    ):
        # GET listing endpoints always allow access but expose the accessible IDs for
        # filtering, so callers with only per-resource scopes get a filtered list
        # (including an empty one) instead of a 403. Restricted to GET so a non-GET
        # id-less route (e.g. POST /agents) is never silently allowed through. Pass
        # the action from the required scope (e.g. "read" for "agents:read") so the
        # cached IDs only include resources the caller is authorised for under it.
        required_action: Optional[str] = None
        if ":" in first_required:
            required_action = first_required.rsplit(":", 1)[1]
        accessible_resource_ids = get_accessible_resource_ids(
            user_scopes, resource_type, admin_scope=admin_scope, action=required_action
        )
        allowed = True

    return RouteScopeCheck(
        allowed=allowed,
        required_scopes=required_scopes,
        accessible_resource_ids=accessible_resource_ids,
    )


DENIES_CLAIM = "denies"


# Claim keys issuers use for granted scopes. When a token has denies, each of these
# present in a claims copy is rewritten, so the copy never shows a denied grant.
SCOPE_CLAIM_KEYS = ("scopes", "scope", "scp", "permissions")
# OAuth issuers write these as one space-delimited string.
_SPACE_DELIMITED_SCOPE_CLAIMS = ("scope", "scp")


def _default_known_scopes() -> FrozenSet[str]:
    """Every scope the default route mappings require, Company routes included."""
    return frozenset(s for required in get_default_scope_mappings(company=True).values() for s in required)


def has_denies(denies: Any) -> bool:
    """Whether a raw ``denies`` claim value changes a token's scopes under :func:`apply_scope_denies`."""
    return denies is not None and denies != []


def restrict_scope_claims(claims: Dict[str, Any], scopes: List[str], scopes_claim: str = "scopes") -> Dict[str, Any]:
    """
    Copy of a token's claims whose scope claims carry ``scopes``, the list
    :func:`apply_scope_denies` returned for the token.

    ``scopes_claim`` is always written. Every other key in :data:`SCOPE_CLAIM_KEYS` is
    rewritten when present. Returns ``claims`` itself when the token has no denies.
    """
    if not has_denies(claims.get(DENIES_CLAIM)):
        return claims
    restricted = dict(claims)
    for key in dict.fromkeys((scopes_claim, *SCOPE_CLAIM_KEYS)):
        if key != scopes_claim and key not in claims:
            continue
        if key in _SPACE_DELIMITED_SCOPE_CLAIMS and isinstance(claims.get(key), str):
            restricted[key] = " ".join(scopes)
        else:
            restricted[key] = list(scopes)
    return restricted


def apply_scope_denies(
    scopes: List[str],
    denies: Any,
    admin_scope: Optional[str] = None,
    known_scopes: Optional[Iterable[str]] = None,
) -> List[str]:
    """
    Remove every grant a token's ``denies`` claim names from its allow scopes.

    Deny-overrides inside one token: the returned list grants no ``(resource, action)``
    that any deny names. Applying it once where the JWT is decoded means every
    consumer of the token's scopes (route gates, resource checks, listings, MCP,
    WebSocket, factories, service-account minting) sees the restricted list.

    Matching follows the managed-roles convention in
    :mod:`agno.os.authz._scope_policy`: ``agents:read`` and ``agents:*:read`` cover
    every agent, and ``agents:x:read`` covers only agent ``x``. An allow is dropped
    when it overlaps a deny with the same action in either direction, so a per-id
    deny also drops the broader allow that covers it ("all agents except x" cannot
    be written as scopes). Over-denying is the chosen failure mode.

    Admin: a deny equal to the admin scope removes the admin scope. Any other deny
    replaces the admin scope with ``known_scopes`` (default: every scope in
    :func:`get_default_scope_mappings`) before filtering, so the caller is no
    longer an admin anywhere.

    Args:
        scopes: Allow scopes from the token.
        denies: Raw ``denies`` claim value. None or empty means no change.
        admin_scope: Configured admin scope (default ``agent_os:admin``).
        known_scopes: Scopes an admin scope expands to when a deny applies.

    Returns:
        The allow scopes with denied grants removed. Returns [] (no grants) when the
        claim or any deny in it is malformed.

    Examples:
        >>> apply_scope_denies(["agents:read", "agents:run"], ["agents:run"])
        ['agents:read']
        >>> apply_scope_denies(["agents:*:run"], ["agents:x:run"])
        []
    """
    if not has_denies(denies):
        return scopes
    if isinstance(denies, str):
        denies = [denies]
    if not isinstance(denies, list) or not all(isinstance(d, str) for d in denies):
        # The token is signed, so a malformed claim is an issuer fault worth surfacing.
        log_warning("JWT denies claim is not a list of strings; granting no scopes")
        return []

    from agno.os.authz._scope_policy import resource_matches, scope_to_resource_action

    configured_admin = admin_scope or AgentOSScope.ADMIN.value
    # Some checks pass no admin_scope and so honour the default spelling even when a
    # custom admin scope is configured. Both spellings are therefore removed from a
    # token with denies; only the configured one is expanded below.
    admin_scopes = {AgentOSScope.ADMIN.value, configured_admin}
    denied_pairs: List[Tuple[str, str]] = []
    admin_denied = False
    for deny in denies:
        if deny in admin_scopes:
            admin_denied = True
            continue
        try:
            denied_pairs.append(scope_to_resource_action(deny))
        except ValueError:
            log_warning(f"JWT denies claim has an unrecognised scope {deny[:100]!r}; granting no scopes")
            return []

    effective: List[str] = []
    for scope in scopes:
        if not isinstance(scope, str):
            continue
        if scope in admin_scopes:
            if scope != configured_admin or admin_denied:
                continue
            if not denied_pairs:
                effective.append(scope)
                continue
            expansion = _default_known_scopes() if known_scopes is None else known_scopes
            effective.extend(sorted(s for s in expansion if s not in admin_scopes))
        else:
            effective.append(scope)

    result: List[str] = []
    for scope in dict.fromkeys(effective):
        try:
            resource, action = scope_to_resource_action(scope)
        except ValueError:
            # An allow the policy parser rejects can still match under parse_scope
            # (e.g. "agents::run" reads as a global grant), so it cannot be checked
            # against the denies. Drop it rather than let it through.
            log_debug(f"Dropping unparseable scope {scope[:100]!r} from a token with denies")
            continue
        overlaps = any(
            action == denied_action
            and (resource_matches(denied_resource, resource) or resource_matches(resource, denied_resource))
            for denied_resource, denied_action in denied_pairs
        )
        if overlaps:
            log_debug(f"Dropping scope {scope[:100]!r}: overlaps a denied scope")
            continue
        result.append(scope)
    return result


def get_scope_value(scope: AgentOSScope) -> str:
    """
    Get the string value of a scope.

    Args:
        scope: The AgentOSScope enum value

    Returns:
        The string value of the scope

    Example:
        >>> get_scope_value(AgentOSScope.ADMIN)
        'admin'
    """
    return scope.value


def get_all_scopes() -> list[str]:
    """
    Get a list of all available scope strings.

    Returns:
        List of all scope string values

    Example:
        >>> scopes = get_all_scopes()
        >>> 'admin' in scopes
        True
    """
    return [scope.value for scope in AgentOSScope]
