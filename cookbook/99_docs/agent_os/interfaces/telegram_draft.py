"""Send a draft through an editor before Telegram posts the finished message."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.workflow import Step, Workflow
from fastapi import FastAPI


def create_app() -> FastAPI:
    from _telegram import check_telegram_settings
    from agno.os.interfaces.telegram import Telegram

    check_telegram_settings()
    drafter = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""Draft a friendly announcement from the user's notes.
Include the event, time and location when supplied.""",
    )
    editor = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""Edit the draft for a group chat. Keep all names, dates and times.
Return only the final message in at most three sentences.""",
    )
    workflow = Workflow(
        id="telegram-announcement",
        name="Telegram Announcement",
        db=SqliteDb(db_file="tmp/telegram_announcement.db"),
        steps=[Step(name="Draft", agent=drafter), Step(name="Edit", agent=editor)],
    )
    return AgentOS(
        workflows=[workflow],
        interfaces=[Telegram(workflow=workflow, streaming=False)],
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app, factory=True, host="127.0.0.1", port=7777)
