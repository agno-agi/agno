"""Answer follow-up questions about a return in the same WhatsApp chat."""

from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.whatsapp import Whatsapp

    for key in (
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_VERIFY_TOKEN",
        "WHATSAPP_APP_SECRET",
    ):
        if not getenv(key, "").strip():
            raise ValueError(f"Set {key} before starting the bot.")

    returns = Agent(
        id="returns",
        model="openai:gpt-6.1-terra",
        instructions="""\
        Answer questions about this store's return policy in two sentences.
        We accept unused items within 30 days of delivery with a receipt.
        Ask for missing details. You cannot issue a refund.
        """,
        db=SqliteDb(db_file="returns.db"),
        add_history_to_context=True,
        num_history_runs=3,
    )
    return AgentOS(
        agents=[returns], interfaces=[Whatsapp(agent=returns)], telemetry=False
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
