"""Offer one proposed Task for review in a dedicated Slack channel."""

from os import getenv
from uuid import uuid4

import uvicorn
from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, OSManager
from fastapi import FastAPI


def create_os() -> AgentOS:
    if not getenv("AGENTOS_PROACTIVE_CHANNEL", "").strip():
        raise ValueError(
            "Set AGENTOS_PROACTIVE_CHANNEL to a test channel before starting Slack."
        )

    from agno.os.interfaces.slack import Slack

    # Give each channel exercise its own database and delivery receipts.
    agent_os = AgentOS(
        db=SqliteDb(db_file=f"tmp/proactive-{uuid4().hex}.db"),
        manager=OSManager(
            model="openai:gpt-6.1-terra",
            access_docs=False,
            proactive=True,
        ),
        scheduler=True,
        scheduler_base_url=f"http://127.0.0.1:{getenv('AGENT_OS_PORT', '7777')}",
        telemetry=False,
    )
    agent_os.interfaces.append(Slack(team=agent_os.manager))
    return agent_os


def propose_task(company: CompanyManager) -> None:
    goal = company.create(
        name="Onboard new teammates",
        objective="Help people run their first agent on day one.",
    )
    company.create_task(
        title="Draft a getting started checklist",
        goal_id=goal["id"],
        brief="Write a three-step checklist for a teammate running their first agent.",
    )


def app() -> FastAPI:
    agent_os = create_os()
    propose_task(CompanyManager(agent_os.db))
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(
        app, factory=True, host="127.0.0.1", port=int(getenv("AGENT_OS_PORT", "7777"))
    )
