"""Watch a Telegram research workflow report its progress as it writes a brief."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.workflow import Step, Workflow
from fastapi import FastAPI


def create_app() -> FastAPI:
    from _telegram import check_telegram_settings
    from agno.os.interfaces.telegram import Telegram
    from agno.tools.duckduckgo import DuckDuckGoTools

    check_telegram_settings()
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        tools=[DuckDuckGoTools()],
        instructions="""Find two reliable sources for the user's topic.
Return concise findings with links and flag gaps in the evidence.""",
    )
    writer = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""Turn the research notes into a short briefing.
Use three bullets and keep the links to the sources.""",
    )
    workflow = Workflow(
        id="telegram-brief",
        name="Research Brief",
        db=SqliteDb(db_file="tmp/telegram_brief.db"),
        steps=[
            Step(name="Research", agent=researcher),
            Step(name="Write", agent=writer),
        ],
    )
    bot = Telegram(
        workflow=workflow,
        streaming=True,
        start_message="Send a topic for a three-point research brief.",
    )
    return AgentOS(workflows=[workflow], interfaces=[bot]).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app, factory=True, host="127.0.0.1", port=7777)
