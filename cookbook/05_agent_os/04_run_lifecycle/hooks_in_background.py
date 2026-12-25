"""Compare AgentOS-wide background hooks with selective background work."""

import argparse
import asyncio
import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.hooks import hook
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.run.agent import RunOutput
from fastapi import FastAPI


# AgentOS can lose the global hook setting when it copies an agent for an HTTP run.
# Mark both callbacks explicitly so they still run after the response.
@hook(run_in_background=True)
def log_request(agent: Agent) -> None:
    print("Request received by", agent.id)


@hook(run_in_background=True)
async def record_global_result(run_output: RunOutput) -> None:
    await asyncio.sleep(1)
    print("Global background hook finished for", run_output.run_id)


def record_blocking_result(run_output: RunOutput) -> None:
    print("Blocking hook checked run", run_output.run_id)


@hook(run_in_background=True)
async def send_notification(run_output: RunOutput) -> None:
    """Simulate a notification without sending data anywhere."""
    await asyncio.sleep(1)
    print("Simulated background notification for", run_output.run_id)


def global_app() -> FastAPI:
    agent = Agent(
        id="global-hooks-agent",
        name="Global Hooks Agent",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(
            id="global-background-hooks-db",
            db_file="tmp/agent_os_global_background_hooks.db",
        ),
        pre_hooks=[log_request],
        post_hooks=[record_global_result],
    )
    return AgentOS(
        id="global-background-hooks-os",
        agents=[agent],
        run_hooks_in_background=True,
        telemetry=False,
    ).get_app()


def mixed_app() -> FastAPI:
    db = SqliteDb(
        id="mixed-background-hooks-db", db_file="tmp/agent_os_mixed_background_hooks.db"
    )
    # AgentAsJudgeEval takes a model instance.
    blocking_eval = AgentAsJudgeEval(
        name="Blocking completeness check",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        db=db,
        criteria="The response directly and completely answers the request.",
        print_summary=True,
        telemetry=False,
    )
    background_eval = AgentAsJudgeEval(
        name="Background clarity check",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        db=db,
        criteria="The response is concise, clear, and easy to act on.",
        print_summary=True,
        run_in_background=True,
        telemetry=False,
    )
    agent = Agent(
        id="mixed-hooks-agent",
        name="Mixed Hooks Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        post_hooks=[
            record_blocking_result,
            blocking_eval,
            send_notification,
            background_eval,
        ],
    )
    return AgentOS(
        id="mixed-background-hooks-os", agents=[agent], telemetry=False
    ).get_app()


def app() -> FastAPI:
    return global_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("global", "mixed"), default="global")
    args = parser.parse_args()
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY on the server.")
    selected = global_app if args.mode == "global" else mixed_app
    uvicorn.run(selected(), host="127.0.0.1", port=7777)
