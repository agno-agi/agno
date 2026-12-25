"""Limit feedback across chat and MCP with one shared PostgreSQL quota."""

import argparse
import json
from os import getenv
from pathlib import Path
from uuid import uuid4

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS, MCPConfig
from agno.os.public import PublicSurface, RateLimit, consume_public_limit
from agno.tools import ToolResult, tool
from fastapi import FastAPI


def app() -> FastAPI:
    db_url = getenv("PAGE_DEMO_DB_URL")
    if not db_url:
        raise SystemExit("Set PAGE_DEMO_DB_URL to a dedicated PostgreSQL database.")
    db = PostgresDb(db_url=db_url)
    feedback_file = Path(f"feedback-{uuid4().hex}.jsonl")

    @tool
    def submit_feedback(message: str) -> ToolResult:
        """Save a reader's feedback for review."""
        message = message.strip()
        if not 5 <= len(message) <= 1000:
            return ToolResult(
                content="Please use 5 to 1,000 characters.", is_error=True
            )

        # In an async tool, use await aconsume_public_limit("feedback").
        decision = consume_public_limit("feedback")
        if not decision.allowed:
            return ToolResult(
                content=f"Try again in {decision.retry_after} seconds.", is_error=True
            )

        with feedback_file.open("a", encoding="utf-8") as out:
            out.write(json.dumps({"message": message}) + "\n")
        return ToolResult(content="Feedback recorded.")

    agent = Agent(
        id="support",
        model="openai:gpt-6.1-terra",
        instructions="""\
Call submit_feedback once when the reader asks to leave feedback.
Report the result and any retry time. Do not retry on your own.""",
        tools=[submit_feedback],
        tool_call_limit=1,
    )
    agent_os = AgentOS(
        telemetry=False,
        id="public-feedback",
        db=db,
        agents=[agent],
        mcp=MCPConfig(tools=[submit_feedback], default_tools=False, stateless=True),
        public=PublicSurface(
            agents=[agent],
            mcp=True,
            namespace="public-feedback",
            limits={"feedback": RateLimit(client_per_minute=2, global_per_minute=30)},
        ),
    )
    application = agent_os.get_app()
    application.state.feedback_file = feedback_file
    return application


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Build the app without starting the server.",
    )
    args = parser.parse_args()
    application = app()
    if args.check:
        print(
            "Chat and MCP share the feedback limit of two per client and thirty globally per minute."
        )
    else:
        print("Accepted feedback will be saved in", application.state.feedback_file)
        uvicorn.run(application, host="127.0.0.1", port=7777)
