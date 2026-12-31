"""Ask Codex to search the Agno documentation through a remote MCP server.

Look for an agno_docs tool call in the streamed response.
"""

from os import getenv

from agno.agents.codex import CodexAgent

if __name__ == "__main__":
    agent = CodexAgent(
        name="Codex Docs Agent",
        model=getenv("CODEX_MODEL", "gpt-6.1-terra"),
        approval_mode="deny_all",
        sandbox_mode="read-only",
        mcp_servers={"agno_docs": {"url": "https://docs.agno.com/mcp"}},
    )

    agent.print_response(
        "Use the agno_docs MCP server to find out what AgentOS is. Answer in two sentences.",
        stream=True,
    )
