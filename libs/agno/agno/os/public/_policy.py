"""Route selection shared by public admission and optional JWT authentication."""

import re
from typing import Any, Collection, Optional

from starlette.routing import Match

from agno.os.config import MCP_SERVER_TOOLS_PATH
from agno.os.scopes import RouteScopeCheck, _check_named_resource_scopes

RUN_ROUTE = re.compile(r"^/(agents|teams|workflows)/([^/]+)/runs(?:/([^/]+)(/cancel)?)?$")


class PublicRoutePolicy:
    def __init__(self, surface: Any, agent_os: Any):
        self.authenticated_api = bool(getattr(agent_os, "authorization", False))
        self._role_store = getattr(agent_os, "_authz_role_store", None)
        self.selected = {
            kind: {component.id for component in getattr(surface, kind)} for kind in ("agents", "teams", "workflows")
        }
        self.mcp = surface.mcp
        self.oauth_paths = agent_os.mcp_auth_exempt_paths() if surface.mcp else []

    def _is_private_run(self, method: str, path: str) -> bool:
        """Private starts and polls have a final named-grant check in PublicMiddleware."""
        match = RUN_ROUTE.fullmatch(path)
        if not match:
            return False
        kind, component_id, run_id, cancellation = match.groups()
        return component_id not in self.selected[kind] and (
            (method == "POST" and not run_id) or (method == "GET" and bool(run_id) and not cancellation)
        )

    async def _check_service_account(
        self,
        kind: str,
        component_id: Optional[str],
        scopes: Collection[str],
        *,
        is_admin: bool,
        polling: bool = False,
        role_id: Optional[str] = None,
    ) -> RouteScopeCheck:
        """Apply the additional named-grant check after normal route authorization."""
        if not isinstance(component_id, str) or not component_id:
            return RouteScopeCheck(allowed=False, required_scopes=[])
        if is_admin or component_id in self.selected[kind]:
            return RouteScopeCheck(allowed=True, required_scopes=[])
        if role_id is not None:
            if self._role_store is None:
                return RouteScopeCheck(allowed=False, required_scopes=[])
            # The provider already checked access, including denies. Private components
            # also require a grant naming the component, even for a managed role.
            entries = await self._role_store._aget_role_scope_entries(role_id)
            scopes = {entry["scope"] for entry in entries if entry["effect"] == "allow"}
        actions = ["run"]
        if polling:
            # GET requires read. Agent and team run handlers also enforce run, whereas
            # the workflow poll handler accepts read alone for service accounts.
            actions = ["read"] if kind == "workflows" else ["read", "run"]
        return _check_named_resource_scopes(scopes, kind, component_id, actions)

    def is_mcp(self, path: str) -> bool:
        # Public MCP admits the protocol endpoint and its OAuth discovery routes, never the
        # plain-HTTP tool runner: that is an operator surface, and a public deployment
        # anonymously running its tools over it would bypass the transport entirely.
        if path == MCP_SERVER_TOOLS_PATH or path.startswith(MCP_SERVER_TOOLS_PATH + "/"):
            return False
        return path == "/mcp" or path.startswith("/mcp/") or path in self.oauth_paths

    def allows_authenticated_websocket(self, scope: Any) -> bool:
        # A custom base-app route can take precedence over Agno's workflow socket.
        # Only the native handler guarantees authentication before any operation.
        from agno.os.utils import flatten_routes

        for route in scope["app"].routes:
            match, _ = route.matches(scope)
            if match == Match.FULL:
                # New FastAPI versions retain an included router as a branch.
                # The native socket is registered in its own one-endpoint router.
                candidates = flatten_routes([route])
                return len(candidates) == 1 and bool(
                    getattr(getattr(candidates[0], "endpoint", None), "_agno_authenticated_workflow_socket", False)
                )
        return False

    def allows_anonymous(self, method: str, path: str) -> bool:
        if path in ("/", "/health") and method in ("GET", "HEAD"):
            return True
        if method == "GET" and path in ("/readyz", "/agents", "/teams"):
            return True
        if self.authenticated_api and method == "GET" and path == "/info":
            return True
        if self.mcp and path in ("/mcp", "/mcp/server-card"):
            return True  # MCP transport and any OAuth provider enforce their own methods/authentication.
        match = RUN_ROUTE.fullmatch(path)
        if method != "POST" or match is None:
            return False
        kind, component_id, run_id, cancellation = match.groups()
        return (
            kind in ("agents", "teams")
            and component_id in self.selected[kind]
            and (run_id is None or cancellation is not None)
        )
