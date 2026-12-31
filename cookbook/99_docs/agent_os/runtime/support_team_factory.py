"""Build a support team with an optional troubleshooting specialist."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.factory import RequestContext
from agno.os import AgentOS
from agno.team import Team, TeamFactory
from fastapi import FastAPI
from pydantic import BaseModel


class SupportOptions(BaseModel):
    troubleshooting: bool = False


def build_support_team(ctx: RequestContext) -> Team:
    billing = Agent(
        id="billing",
        name="Billing Agent",
        role="Explain billing terms and ask for missing invoice details.",
        model="openai:gpt-6.1-terra",
    )
    members: list[Agent | Team] = [billing]
    if isinstance(ctx.input, SupportOptions) and ctx.input.troubleshooting:
        members.append(
            Agent(
                id="technical",
                name="Tech Support Agent",
                role="Identify the failing operation and suggest a diagnostic check.",
                model="openai:gpt-6.1-terra",
            )
        )
    return Team(
        name="Support Team",
        model="openai:gpt-6.1-terra",
        members=members,
        instructions="""\
Delegate each issue to an available specialist.
Flag any issue that requires a specialist who is missing from this team.
""",
    )


def app() -> FastAPI:
    db = SqliteDb(db_file="tmp/support_team_factory.db")
    factory = TeamFactory(
        id="support-team",
        name="Support Team",
        factory=build_support_team,
        input_schema=SupportOptions,
        db=db,
    )
    return AgentOS(teams=[factory], db=db).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
