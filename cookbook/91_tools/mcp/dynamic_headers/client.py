"""Send the current user's identity to a local MCP tool through AgentOS."""

from agno.agent import Agent
from agno.os import AgentOS
from agno.run import RunContext
from agno.team import Team
from agno.tools.mcp import MCPTools


def header_provider(
    run_context: RunContext | None = None,
    agent: Agent | None = None,
    team: Team | None = None,
) -> dict[str, str]:
    """Discovery runs before a user asks a question, so the context can be absent."""
    owner = agent or team
    metadata = (run_context.metadata if run_context else None) or {}
    return {
        "X-User-ID": (run_context.user_id if run_context else None) or "anonymous",
        "X-Session-ID": (run_context.session_id if run_context else None) or "unknown",
        "X-Run-ID": (run_context.run_id if run_context else None) or "unknown",
        "X-Tenant-ID": str(metadata.get("tenant_id", "no-tenant")),
        "X-Agent-Name": (owner.name if owner else None) or "unnamed-agno-entity",
    }


mcp_tools = MCPTools(
    url="http://127.0.0.1:8000/mcp",
    transport="streamable-http",
    header_provider=header_provider,
    include_tools=["greet"],
)

dynamic_headers_agent = Agent(
    id="dynamic-header-agent",
    name="Dynamic Header Agent",
    model="openai:gpt-6.1-terra",
    instructions="""Use greet for the requested name.
Return the greeting exactly as the tool provides it.""",
    tools=[mcp_tools],
)

agent_os = AgentOS(
    description="AgentOS-managed MCP client with dynamic request headers",
    agents=[dynamic_headers_agent],
)
app = agent_os.get_app()


if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777)
