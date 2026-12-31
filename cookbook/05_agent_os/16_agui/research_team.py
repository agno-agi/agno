"""
Serve a Research Team over AG-UI
================================

Mount an AgentOS Team on AG-UI so member tool calls and the coordinated final
answer share one protocol event stream.

Prerequisites: OPENAI_API_KEY and internet access
Run: .venvs/demo/bin/python cookbook/05_agent_os/16_agui/research_team.py
Try: Request a sourced technology brief at http://localhost:7777/research-team/agui
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.team import Team
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.agui import AGUI
    from agno.tools.websearch import WebSearchTools

    db = SqliteDb(
        id="agui-research-team-db",
        db_file="tmp/agui_research_team.db",
    )

    researcher = Agent(
        id="agui-researcher",
        name="Researcher",
        role="Find current, relevant source material.",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[WebSearchTools()],
        instructions="Search the web, prefer primary sources, and return concise findings with URLs.",
    )

    writer = Agent(
        id="agui-writer",
        name="Writer",
        role="Turn research into a short, readable brief.",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="Synthesize supplied research without inventing unsupported facts.",
    )

    research_team = Team(
        id="agui-research-team",
        name="AG-UI Research Team",
        model="openai:gpt-6.1-terra",
        db=db,
        members=[researcher, writer],
        instructions="""\
Ask the Researcher to gather sources and the Writer to synthesize them.
Return a concise brief with source links.
""",
        show_members_responses=True,
    )

    agent_os = AgentOS(
        id="agui-research-team-os",
        description="A coordinated research Team served through AG-UI.",
        teams=[research_team],
        interfaces=[AGUI(team=research_team, prefix="/research-team")],
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
