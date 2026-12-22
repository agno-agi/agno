"""Share a feedback quota between Agent chat and native MCP.

Run with PAGE_DEMO_DB_URL pointing to PostgreSQL. Chat also needs OPENAI_API_KEY.
"""

import json
from os import getenv
from pathlib import Path

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS, MCPConfig
from agno.os.public import PublicSurface, RateLimit, consume_public_limit
from agno.tools import ToolResult, tool


@tool
def submit_feedback(message: str) -> ToolResult:
    """Save a reader's feedback for review."""
    message = message.strip()
    if not 5 <= len(message) <= 1000:
        return ToolResult(content="Please use 5 to 1,000 characters.", is_error=True)

    # In an async tool, use await aconsume_public_limit("feedback").
    decision = consume_public_limit("feedback")
    if not decision.allowed:
        return ToolResult(
            content=f"Try again in {decision.retry_after} seconds.", is_error=True
        )

    # A local file keeps the demo small. Use your application's store in production.
    with Path("feedback.jsonl").open("a", encoding="utf-8") as out:
        out.write(json.dumps({"message": message}) + "\n")
    return ToolResult(content="Feedback recorded.")


agent = Agent(
    id="support",
    model="openai:gpt-6.1-terra",
    instructions="""Call submit_feedback when a reader asks to leave feedback.
    Tell the reader whether it was recorded and include any retry time.""",
    tools=[submit_feedback],
)
agent_os = AgentOS(
    id="public-feedback",
    db=PostgresDb(
        db_url=getenv(
            "PAGE_DEMO_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/page_demo"
        )
    ),
    agents=[agent],
    mcp=MCPConfig(tools=[submit_feedback], default_tools=False, stateless=True),
    public=PublicSurface(
        agents=[agent],
        mcp=True,
        namespace="public-feedback",
        limits={"feedback": RateLimit(client_per_minute=2, global_per_minute=30)},
    ),
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777)
