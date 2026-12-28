"""Route a Slack attachment or a creative request to a specialist."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.team import Team
from fastapi import FastAPI


def create_app() -> FastAPI:
    from agno.os.interfaces.slack import Slack
    from agno.tools.openai import OpenAITools
    from agno.tools.websearch import WebSearchTools

    analyst = Agent(
        name="Visual Analyst",
        role="Describe images and summarize attached documents.",
        model="openai:gpt-6.1-terra",
        instructions="Identify visible details and call out anything you cannot read.",
    )
    designer = Agent(
        name="Designer",
        role="Research public design references and create original illustrations.",
        model="openai:gpt-6.1-terra",
        tools=[
            WebSearchTools(),
            OpenAITools(enable_transcription=False, enable_speech_generation=False),
        ],
        instructions="""Search for public sources when the user asks for references.
Only generate an image when requested. Add a one-sentence caption.""",
    )
    team = Team(
        id="slack-design-team",
        name="Design Team",
        model="openai:gpt-6.1-terra",
        members=[analyst, designer],
        db=SqliteDb(db_file="tmp/slack_design_team.db"),
        instructions="""Ask the Visual Analyst about uploaded material.
Send requests for references or original illustrations to the Designer.
For a variation on a supplied image, give the Designer the Analyst's description.""",
    )
    bot = Slack(
        team=team,
        suggested_prompts=[
            {"title": "Review", "message": "What stands out in this poster?"},
            {"title": "Research", "message": "Find examples of high-contrast signage."},
        ],
    )
    return AgentOS(teams=[team], interfaces=[bot]).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app, factory=True, host="127.0.0.1", port=7777)
