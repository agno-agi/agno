"""Combine parallel visual analysis and web research in one Slack reply."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.workflow import Parallel, Step, Workflow
from fastapi import FastAPI


def create_app() -> FastAPI:
    from agno.os.interfaces.slack import Slack
    from agno.tools.openai import OpenAITools
    from agno.tools.websearch import WebSearchTools

    analyst = Agent(
        name="Visual Analyst",
        model="openai:gpt-6.1-terra",
        instructions="""Describe the attachment's composition, text and color choices.
For a text-only request, describe the visual goal.""",
    )
    researcher = Agent(
        name="Design Researcher",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
        instructions="""Search for design guidance using the public topic in the request.
Include links. Keep attachment contents out of search queries.""",
    )
    editor = Agent(
        name="Design Editor",
        model="openai:gpt-6.1-terra",
        tools=[OpenAITools(enable_transcription=False, enable_speech_generation=False)],
        instructions="""Combine the analysis and sources into a short design brief.
Recommend one change and explain why. Only generate an image when explicitly asked.""",
    )
    analyze = Step(name="Analyze", agent=analyst)
    research = Step(name="Research", agent=researcher)
    workflow = Workflow(
        id="slack-design-review",
        name="Design Review",
        db=SqliteDb(db_file="tmp/slack_design_review.db"),
        steps=[
            # Parallel takes individual steps despite its list annotation.
            Parallel(analyze, research, name="Gather evidence"),  # type: ignore[arg-type]
            Step(name="Write brief", agent=editor),
        ],
    )
    return AgentOS(
        workflows=[workflow], interfaces=[Slack(workflow=workflow)]
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app, factory=True, host="127.0.0.1", port=7777)
