"""Connect Claude to the public DeepWiki MCP server to explore the Agno repository."""

from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.utils.models.claude import MCPServerConfiguration

if __name__ == "__main__":
    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-20250514",
            betas=["mcp-client-2025-04-04"],
            mcp_servers=[
                MCPServerConfiguration(
                    type="url", name="deepwiki", url="https://mcp.deepwiki.com/mcp"
                )
            ],
        )
    )

    agent.print_response("Tell me about https://github.com/agno-agi/agno", stream=True)
