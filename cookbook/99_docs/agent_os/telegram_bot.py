"""Turn meeting notes in Telegram into action items and group them by owner."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from _telegram import check_telegram_settings
    from agno.os.interfaces.telegram import Telegram

    check_telegram_settings()
    notes = Agent(
        id="meeting-notes",
        model="openai:gpt-6.1-terra",
        instructions="""\
        Extract action items, owners and deadlines from the meeting notes.
        Mark missing details as unassigned.
        """,
        db=SqliteDb(db_file="meetings.db"),
        add_history_to_context=True,
        num_history_runs=3,
    )
    bot = Telegram(agent=notes, start_message="Send me your meeting notes.")
    return AgentOS(agents=[notes], interfaces=[bot], telemetry=False).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
