"""Limit a Deep Research agent to one remote, read-only MCP tool."""

import os
from urllib.parse import urlsplit

from agno.agent import Agent
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    url = os.getenv("DEMO_MCP_URL", "")
    server = urlsplit(url)
    if (
        server.scheme != "https"
        or not server.hostname
        or server.username is not None
        or server.query
        or server.fragment
    ):
        raise SystemExit(
            "Set DEMO_MCP_URL to a public HTTPS demo endpoint without credentials."
        )

    agent = Agent(
        model=GeminiInteractions(
            agent="deep-research-preview-04-2026",
            thinking_summaries="auto",
            mcp_servers=[
                {
                    "name": "deployment_tracker",
                    "url": url,
                    "allowed_tools": [{"tools": ["get_status"]}],
                }
            ],
        ),
    )
    report = agent.run(
        "Use get_status to check the last demo deployment. Summarize any issues."
    )
    report.raise_for_status()
    print(report.content)
