"""Serve the same agent and team over HTTP and optionally over A2A."""

from argparse import ArgumentParser
from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.team import Team
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI


def echo(step_input: StepInput) -> StepOutput:
    return StepOutput(content=str(step_input.input))


def create_app(*, a2a: bool = False) -> FastAPI:
    if len(getenv("OS_SECURITY_KEY", "").strip()) < 24:
        raise ValueError(
            "Set OS_SECURITY_KEY to a random token of at least 24 characters."
        )

    db = SqliteDb(db_file="tmp/reference-runs.db")
    agent = Agent(
        id="reference-agent",
        name="Reference Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        add_history_to_context=True,
    )
    writer = Agent(
        id="writing-assistant",
        name="Writing Assistant",
        model="openai:gpt-6.1-terra",
        role="Write clear explanations with concrete examples.",
    )
    team = Team(
        id="reference-team",
        name="Reference Team",
        model="openai:gpt-6.1-terra",
        members=[writer],
        db=db,
        store_member_responses=True,
        store_events=True,
    )
    # Use the echo workflow to try the protocol without a model request.
    workflow = Workflow(
        id="reference-workflow",
        name="Reference Workflow",
        db=db,
        steps=[Step(name="Echo", executor=echo)],
    )
    return AgentOS(
        db=db,
        agents=[agent],
        teams=[team],
        workflows=[workflow],
        a2a_interface=a2a,
        telemetry=False,
    ).get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--a2a", action="store_true", help="Enable the A2A endpoints.")
    args = parser.parse_args()
    uvicorn.run(create_app(a2a=args.a2a), host="127.0.0.1", port=7777)
