"""Connect Claude to the public DeepWiki MCP server to explore the Agno repository."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude
    from agno.utils.models.claude import MCPServerConfiguration

    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-6",
            betas=["mcp-client-2025-11-20"],
            mcp_servers=[
                MCPServerConfiguration(
                    type="url", name="deepwiki", url="https://mcp.deepwiki.com/sse"
                )
            ],
        ),
        tools=[{"type": "mcp_toolset", "mcp_server_name": "deepwiki"}],
    )

    agent.print_response(
        "Use DeepWiki to find where agno-agi/agno defines Agent. Link to the file and summarize its role.",
        stream=True,
    )
