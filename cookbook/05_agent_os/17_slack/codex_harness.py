"""
Codex in Slack with Native Approvals
====================================

Serve a CodexAgent in Slack. Codex asks before it runs a shell command; Slack
shows each request as an Approve / Deny card and the click answers Codex.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY, CODEX_API_KEY or `codex login`
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/codex_harness.py
Try in Slack: Ask "Run python shipping.py and tell me what it prints."
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history
"""

import os
from pathlib import Path

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.agents.codex import CodexAgent
    from agno.os.interfaces.slack import Slack

    workspace = (
        Path(__file__).resolve().parents[2]
        / "06_coding_agents"
        / "data"
        / "sample_project"
    )

    db = SqliteDb(
        id="slack-codex-harness-db",
        db_file="tmp/slack_codex_harness.db",
    )

    codex_agent = CodexAgent(
        id="slack-codex-harness",
        name="Codex Shipping Reviewer",
        db=db,
        model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
        cwd=str(workspace),
        sandbox_mode="read-only",
        approval_policy="untrusted",
        reasoning_effort="low",
    )

    agent_os = AgentOS(
        id="slack-codex-harness-os",
        description="AgentOS serving a Codex harness in Slack with native approvals.",
        db=db,
        agents=[codex_agent],
        interfaces=[Slack(agent=codex_agent)],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
