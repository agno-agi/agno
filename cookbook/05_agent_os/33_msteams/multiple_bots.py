"""
Mount Multiple Microsoft Teams Bots
===================================

Serve a basic bot and a research bot from one AgentOS. Each Teams bot has its
own app registration, URL prefix, identity, and entity-scoped sessions.

Prerequisites: OPENAI_API_KEY and the six bot-specific variables in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/multiple_bots.py
Try in Teams: Tell the basic bot a project name, then ask the research bot for it.
"""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def required_env(name: str) -> str:
    value = getenv(name, "").strip()
    if not value:
        raise ValueError(f"{name} is required for this example")
    return value


def app() -> FastAPI:
    from agno.os.interfaces.msteams import MSTeams
    from agno.tools.websearch import WebSearchTools

    basic_app_id = required_env("BASIC_MICROSOFT_APP_ID")
    basic_app_password = required_env("BASIC_MICROSOFT_APP_PASSWORD")
    basic_tenant_id = required_env("BASIC_MICROSOFT_APP_TENANT_ID")
    research_app_id = required_env("RESEARCH_MICROSOFT_APP_ID")
    research_app_password = required_env("RESEARCH_MICROSOFT_APP_PASSWORD")
    research_tenant_id = required_env("RESEARCH_MICROSOFT_APP_TENANT_ID")

    if basic_app_id.casefold() == research_app_id.casefold():
        raise ValueError("Use distinct app registrations for the two Teams bots.")

    db = SqliteDb(
        id="msteams-multiple-bots-db",
        db_file="tmp/msteams_multiple_bots.db",
    )

    basic_bot = Agent(
        id="msteams-basic-bot",
        name="Teams Basic Bot",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Answer clearly and concisely.
Introduce yourself as the Basic Bot.
""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    research_bot = Agent(
        id="msteams-research-bot",
        name="Teams Research Bot",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[WebSearchTools()],
        instructions="""\
Research current questions and cite source links.
Introduce yourself as the Research Bot.
""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    agent_os = AgentOS(
        id="msteams-multiple-bots-os",
        description="AgentOS serving two separately registered Microsoft Teams bots.",
        agents=[basic_bot, research_bot],
        interfaces=[
            MSTeams(
                agent=basic_bot,
                prefix="/basic",
                app_id=basic_app_id,
                app_password=basic_app_password,
                tenant_id=basic_tenant_id,
            ),
            MSTeams(
                agent=research_bot,
                prefix="/research",
                app_id=research_app_id,
                app_password=research_app_password,
                tenant_id=research_tenant_id,
            ),
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
