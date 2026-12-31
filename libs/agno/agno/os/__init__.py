from typing import TYPE_CHECKING, Any

from agno.company.config import CompanyConfig, GoalsConfig
from agno.job_queue import QueueConfig, RedisCoordination
from agno.os.app import AgentOS
from agno.os.auth import create_dev_token
from agno.os.authz import Authorization, UserDirectory
from agno.os.config import MCP_BUILTIN_TAGS, CORSConfig, MCPBuiltinTag, MCPConfig, MCPServerConfig
from agno.os.manager import OSManager, Proactive
from agno.os.settings import AgentOSSettings

if TYPE_CHECKING:
    from agno.os.mcp_auth_agno import AgentOSAuth
    from agno.os.mcp_auth_builtin import AgentOSBuiltinAuth

__all__ = [
    "AgentOS",
    "AgentOSSettings",
    "GoalsConfig",
    "CompanyConfig",
    "OSManager",  # AgentOS(manager=OSManager(...)): the conversational entry point to the OS
    "Proactive",  # OSManager(proactive=Proactive(...)): scheduled checks that post to Slack
    "Authorization",  # verification + roles + audit + the /authz admin API, wired into AgentOS
    "UserDirectory",  # the credential-less roster, AgentOS(user_directory=...)
    "CORSConfig",
    "MCPConfig",
    "MCPServerConfig",  # deprecated alias of MCPConfig
    "MCPBuiltinTag",
    "MCP_BUILTIN_TAGS",
    "QueueConfig",
    "RedisCoordination",
    "create_dev_token",  # mint a local dev JWT so you can "be" any user without an IdP
]


def __getattr__(name: str) -> Any:
    # Lazy so importing agno.os does not require the `mcp` extra (fastmcp); the MCP OAuth
    # servers are only pulled in when a deployment actually uses one.
    if name == "AgentOSBuiltinAuth":
        from agno.os.mcp_auth_builtin import AgentOSBuiltinAuth

        return AgentOSBuiltinAuth
    if name == "AgentOSAuth":
        from agno.os.mcp_auth_agno import AgentOSAuth

        return AgentOSAuth
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
