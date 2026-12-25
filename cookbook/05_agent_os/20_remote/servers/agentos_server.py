"""Host two agents, a team and a workflow for the local remote examples."""

from argparse import ArgumentParser
from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, AgentOSSettings
from agno.team import Team
from agno.tools.calculator import CalculatorTools
from agno.workflow import Step, Workflow
from fastapi import FastAPI


def app(a2a: bool = False) -> FastAPI:
    db = SqliteDb(id="remote-agentos-db", db_file="tmp/remote_agentos.db")
    assistant = Agent(
        id="assistant-agent",
        name="Remote Assistant",
        description="A remote assistant with exact arithmetic tools.",
        model="openai:gpt-6.1-terra",
        instructions="""\
Use the calculator for arithmetic.
Explain the result in one sentence.
""",
        tools=[CalculatorTools()],
        db=db,
        add_history_to_context=True,
    )
    researcher = Agent(
        id="researcher-agent",
        name="Remote Researcher",
        description="A remote specialist that explains technical concepts.",
        model="openai:gpt-6.1-terra",
        instructions="""\
Explain technical concepts using established knowledge.
State any assumptions and keep the answer short.
Do not claim to have searched external sources.
""",
        db=db,
    )
    team = Team(
        id="research-team",
        name="Remote Research Team",
        description="A remote Team that coordinates calculation and explanation.",
        model="openai:gpt-6.1-terra",
        members=[assistant, researcher],
        instructions="""\
Delegate arithmetic to the remote assistant and conceptual questions to the researcher.
Return one concise combined answer.
""",
        show_members_responses=True,
        db=db,
    )
    workflow = Workflow(
        id="qa-workflow",
        name="Remote QA Workflow",
        description="A one-step remote Workflow backed by the assistant.",
        steps=[Step(name="Answer Question", agent=assistant)],
        db=db,
    )
    return AgentOS(
        id="remote-agentos",
        name="Remote AgentOS",
        description="Native AgentOS backend for RemoteAgent, RemoteTeam, and RemoteWorkflow.",
        db=db,
        agents=[assistant, researcher],
        teams=[team],
        workflows=[workflow],
        a2a_interface=a2a,
        settings=AgentOSSettings(os_security_key=getenv("OS_SECURITY_KEY")),
    ).get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--a2a", action="store_true", help="Also serve A2A endpoints.")
    args = parser.parse_args()
    uvicorn.run(app(a2a=args.a2a), host="127.0.0.1", port=7780)
