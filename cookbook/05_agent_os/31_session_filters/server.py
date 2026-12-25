"""Search six sample sessions by user, agent, team and date."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.session import AgentSession, TeamSession
from agno.team import Team
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

DAY = 86_400
START = 1_767_225_600  # 2026-01-01T00:00:00Z

SAMPLES = [
    ("billing-question", "support", "alice", "Billing question", 0),
    ("refund-request", "support", "alice", "Refund request", 1),
    ("pricing-plans", "sales", "alice", "Pricing plans", 2),
    ("billing-dispute", "support", "bob", "Billing dispute", 3),
    ("upgrade-quote", "sales", "bob", "Upgrade quote", 4),
]


def app() -> FastAPI:
    # One in-memory database shared by this server's request threads.
    db = SqliteDb(
        db_engine=create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    )
    for session_id, agent_id, user_id, name, day in SAMPLES:
        db.upsert_session(
            AgentSession(
                session_id=session_id,
                agent_id=agent_id,
                user_id=user_id,
                session_data={"session_name": name},
                created_at=START + day * DAY,
            )
        )
    db.upsert_session(
        TeamSession(
            session_id="billing-escalation",
            team_id="support-team",
            user_id="alice",
            session_data={"session_name": "Billing escalation"},
            created_at=START + 5 * DAY,
        )
    )

    support_agent = Agent(id="support", name="Support", model="openai:gpt-6.1-terra")
    sales_agent = Agent(id="sales", name="Sales", model="openai:gpt-6.1-terra")
    support_team = Team(
        id="support-team",
        name="Support Team",
        model="openai:gpt-6.1-terra",
        members=[support_agent],
    )

    agent_os = AgentOS(
        telemetry=False,
        id="session-filters-demo",
        name="Session Filters Demo",
        db=db,
        agents=[support_agent, sales_agent],
        teams=[support_team],
    )

    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app(), host="127.0.0.1", port=7779)
