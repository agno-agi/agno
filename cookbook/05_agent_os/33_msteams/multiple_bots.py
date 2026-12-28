"""
Mount Multiple Microsoft Teams Bots
===================================

Serve a basic bot and a research bot from one AgentOS. Each Teams bot has its
own app registration, URL prefix, identity, and entity-scoped sessions.

Prerequisites: OPENAI_API_KEY and the six bot-specific variables in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/multiple_bots.py
Try in Teams: Tell the basic bot your project name, then ask the research bot for it; their histories stay separate
"""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.msteams import MSTeams
from agno.tools.websearch import WebSearchTools


def required_env(name: str) -> str:
    value = getenv(name)
    if not value:
        raise ValueError(f"{name} is required for this example")
    return value


# ---------------------------------------------------------------------------
# Create the Multi-Bot Teams AgentOS
# ---------------------------------------------------------------------------

basic_app_id = required_env("BASIC_MICROSOFT_APP_ID")
basic_app_password = required_env("BASIC_MICROSOFT_APP_PASSWORD")
basic_tenant_id = required_env("BASIC_MICROSOFT_APP_TENANT_ID")
research_app_id = required_env("RESEARCH_MICROSOFT_APP_ID")
research_app_password = required_env("RESEARCH_MICROSOFT_APP_PASSWORD")
research_tenant_id = required_env("RESEARCH_MICROSOFT_APP_TENANT_ID")

db = SqliteDb(
    id="msteams-multiple-bots-db",
    db_file="tmp/msteams_multiple_bots.db",
)

basic_bot = Agent(
    id="msteams-basic-bot",
    name="Teams Basic Bot",
    model=OpenAIResponses(id="gpt-5.5"),
    db=db,
    instructions=[
        "Answer clearly and concisely.",
        "Introduce yourself as the Basic Bot.",
    ],
    add_history_to_context=True,
    num_history_runs=3,
)

research_bot = Agent(
    id="msteams-research-bot",
    name="Teams Research Bot",
    model=OpenAIResponses(id="gpt-5.5"),
    db=db,
    tools=[WebSearchTools()],
    instructions=[
        "Research current questions and cite source links.",
        "Introduce yourself as the Research Bot.",
    ],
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
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Multi-Bot Teams Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
