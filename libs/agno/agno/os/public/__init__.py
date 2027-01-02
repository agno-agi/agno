"""Opt-in anonymous component serving with shared PostgreSQL admission."""

from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, List, Optional, Tuple
from weakref import ReferenceType, ref

from agno.os._public_context import NotPublicRequestError, _request_limiter
from agno.os.public._limits import Admission, PublicLimiter, RateLimit

_client_id: ContextVar[str] = ContextVar("agno_public_client_id", default="unknown")


def get_public_client_id() -> str:
    """Framework-resolved identity for tool-side quotas; never a model argument."""
    return _client_id.get()


def consume_public_limit(bucket: str, *, cost: int = 1) -> Admission:
    """Charge the active public client's quota before a tool performs work.

    Returns a denial with retry information when the quota is exhausted.
    Raises NotPublicRequestError if the caller was never admitted as public, and
    RuntimeError if its request has ended. Admission errors propagate.
    """
    decision = _request_limiter().consume(bucket, client_id=get_public_client_id(), cost=cost)
    # A worker may have outlived the request while waiting for PostgreSQL.
    _request_limiter()
    return decision


async def aconsume_public_limit(bucket: str, *, cost: int = 1) -> Admission:
    """Async equivalent of consume_public_limit with the same request lifetime and errors."""
    decision = await _request_limiter().aconsume(bucket, client_id=get_public_client_id(), cost=cost)
    _request_limiter()
    return decision


@dataclass(frozen=True)
class FileUploadLimits:
    max_files: int = 4
    max_file_bytes: int = 8 * 1024 * 1024
    allowed_types: Tuple[Tuple[str, str], ...] = ()

    def __post_init__(self):
        if not 1 <= self.max_files <= 12 or self.max_file_bytes <= 0:
            raise ValueError("Invalid file upload limits")
        for suffix, mime in self.allowed_types:
            if not suffix.startswith(".") or suffix != suffix.lower() or mime != mime.lower() or "/" not in mime:
                raise ValueError("Upload types must be lowercase suffix/MIME pairs")


@dataclass
class PublicSurface:
    """Explicitly select components for bounded public execution.

    Successful runs retain native output, including Team member tool results and
    failure details when the leader recovers. Selecting a Team does not expose
    independent member routes. Failed top-level runs use sanitized public errors.

    With AgentOS(authorization=True), anonymous requests retain these limits while
    verified JWT callers use the normal REST API with endpoint permissions. MCP
    remains restricted to its explicit tools and public limits. Verified service
    accounts need scopes naming the component or admin access to run and poll
    registered components omitted here. The same scope rule applies to workflow
    sockets. HTTP runs retain public input limits and quotas.
    Selecting a workflow still requires authentication, even on an open server.

    Rate limits use ``namespace``, then an explicitly supplied ``AgentOS.id``, then
    ``"default"``. The configured ``namespace`` stays unchanged. After startup,
    ``limiter.namespace`` holds the resolved value. Replicas share counters across
    restarts. Use distinct namespaces for independent applications sharing a
    PostgreSQL database, even if they use separate schemas.

    ``enforce_browser_origins=True`` rejects run and workflow-socket requests with
    an Origin outside AgentOS's exact/regex CORS policy. Browsers also send Origin
    on same-origin POSTs and WebSockets, so a page served from the AgentOS's own
    domain is rejected unless that origin is listed too. Requests without Origin
    retain their native authentication and quotas. It does not trust client IPs.

    Rate limits use ``request.client.host`` by default. Set ``client_ip_header``
    only behind a trusted proxy that sets or overwrites the named header and
    prevents direct access to the application. It must supply a single global
    IP address. Missing or invalid values share the ``"unknown"`` identity.
    For custom identification, supply a ``client_id`` callback instead.
    """

    agents: List[Any] = field(default_factory=list)
    teams: List[Any] = field(default_factory=list)
    workflows: List[Any] = field(default_factory=list)
    mcp: bool = False
    namespace: Optional[str] = None
    limits: Optional[Dict[str, RateLimit]] = None
    client_id: Optional[Callable] = None
    # Reject browser run/socket requests outside AgentOS's CORS origin policy.
    enforce_browser_origins: bool = False
    uploads: Optional[FileUploadLimits] = None
    max_body_bytes: int = 12 * 1024 * 1024
    max_run_seconds: float = 240
    max_output_bytes: int = 1024 * 1024
    max_active_runs: int = 8
    client_ip_header: Optional[str] = None
    _limiter: Optional[PublicLimiter] = field(default=None, init=False, repr=False)
    _bound_to: Optional[ReferenceType] = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        self._validate_client_identity()

    def _validate_client_identity(self) -> None:
        header = self.client_ip_header
        if header is None:
            return
        if self.client_id is not None:
            raise ValueError("PublicSurface client_id and client_ip_header are mutually exclusive")
        if not isinstance(header, str) or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", header):
            raise ValueError("PublicSurface client_ip_header must be a valid HTTP header name")

    @property
    def limiter(self) -> PublicLimiter:
        if self._limiter is None or not self._limiter.ready:
            raise ValueError("PublicSurface limiter is not prepared")
        return self._limiter

    def _bind(self, agent_os: Any) -> PublicSurface:
        from agno.agent import Agent
        from agno.db.postgres import PostgresDb
        from agno.team import Team
        from agno.workflow import Workflow

        self._validate_client_identity()
        if not isinstance(agent_os.db, PostgresDb):
            raise ValueError("PublicSurface requires a synchronous PostgreSQL AgentOS db")
        # A second app needs its own database pool and must resolve its own fallback.
        if self._bound_to is not None and self._bound_to() is not agent_os:
            return replace(self)._bind(agent_os)

        namespace = self.namespace if self.namespace is not None else agent_os._explicit_id
        if namespace is None:
            namespace = "default"
        if not isinstance(namespace, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", namespace):
            setting = (
                "PublicSurface.namespace" if self.namespace is not None else "AgentOS.id used for public rate limits"
            )
            raise ValueError(
                f"{setting} must be 1-64 characters, start with a letter or digit, "
                "and contain only ASCII letters, digits, or _ . : -"
            )
        if min(self.max_body_bytes, self.max_run_seconds, self.max_output_bytes, self.max_active_runs) <= 0:
            raise ValueError("PublicSurface request bounds must be positive")

        def private(component: Any) -> bool:
            return getattr(component, "_private_management", False) is True or (
                agent_os._manager is not None and agent_os._manager.owns(component)
            )

        for field_name, kind in (("agents", Agent), ("workflows", Workflow), ("teams", Team)):
            registered = getattr(agent_os, field_name)
            selected: List[Any] = []
            by_id: Dict[Optional[str], Any] = {}
            for component in registered or []:
                if not isinstance(component, kind):
                    continue
                if component.id in by_id and by_id[component.id] is not component:
                    raise ValueError("Conflicting registered public component IDs")
                by_id[component.id] = component
            for component in getattr(self, field_name):
                if not isinstance(component, kind) or not any(component is entry for entry in registered or []):
                    raise ValueError("PublicSurface must select registered objects of the matching component kind")
                if private(component):
                    raise ValueError("PublicSurface cannot expose Super Agent or its management workflow")
                if not component.id or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", component.id):
                    raise ValueError("PublicSurface requires stable component IDs")
                if not any(component is entry for entry in selected):
                    selected.append(component)
            setattr(self, field_name, selected)
        if self.mcp:
            config = agent_os.mcp_config
            if not agent_os.mcp or config is None or config.default_tools or not config.stateless:
                raise ValueError("Public MCP requires MCPConfig(tools=[...], default_tools=False, stateless=True)")
            from agno.os.mcp import _enabled_builtin_tags, _split_tool_entries

            custom, exposures = _split_tool_entries(config, agent_os)
            if any(private(component) for _, component, _ in exposures):
                raise ValueError("Public MCP cannot expose Super Agent or its management workflow")
            for tool in custom:
                entrypoint = getattr(tool, "entrypoint", tool)
                owner = getattr(entrypoint, "__self__", tool)
                if getattr(owner, "_private_management", False) is True:
                    raise ValueError("Public MCP cannot expose Super Agent management tools")
            enabled_tags = _enabled_builtin_tags(config, has_exposures=bool(exposures))
            if enabled_tags & {"core", "lifecycle"}:
                raise ValueError(
                    "Public MCP cannot expose continue_run or cancel_run. The lifecycle tools were explicitly "
                    "enabled for exposed components; set lifecycle_tools=False or "
                    'exclude_tags={"lifecycle"} in MCPConfig to disable them.'
                )
        if self._limiter is None:
            self._limiter = PublicLimiter(agent_os.db.db_engine, namespace, self.limits)
        self._bound_to = ref(agent_os)
        return self


__all__ = [
    "PublicSurface",
    "RateLimit",
    "FileUploadLimits",
    "get_public_client_id",
    "Admission",
    "NotPublicRequestError",
    "consume_public_limit",
    "aconsume_public_limit",
]
