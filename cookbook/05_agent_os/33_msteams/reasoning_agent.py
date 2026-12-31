"""
Show Agent Reasoning on Microsoft Teams
=======================================

Enable the Teams interface's show_reasoning option. ReasoningTools gives the
Agent think and analyze steps, and the interface sends them ahead of the
Agent's final response.

Prerequisites: OPENAI_API_KEY and the MICROSOFT_APP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/reasoning_agent.py
Try in Teams: Ask "Compare response caching and request batching for reducing API latency."
"""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.msteams import MSTeams
    from agno.tools.reasoning import ReasoningTools

    if not getenv("MICROSOFT_APP_ID", "").strip():
        raise ValueError("Set MICROSOFT_APP_ID before starting the Teams server.")

    db = SqliteDb(
        id="msteams-reasoning-db",
        db_file="tmp/msteams_reasoning.db",
    )

    reasoning_agent = Agent(
        id="msteams-reasoning-agent",
        name="Teams Reasoning Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[ReasoningTools(add_instructions=True)],
        instructions="""\
Compare the options against the user's requirements.
Briefly explain the trade-offs and finish with a recommendation.
""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    agent_os = AgentOS(
        id="msteams-reasoning-os",
        description="AgentOS that shows reasoning steps through Microsoft Teams.",
        agents=[reasoning_agent],
        interfaces=[
            MSTeams(
                agent=reasoning_agent,
                show_reasoning=True,
            )
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
