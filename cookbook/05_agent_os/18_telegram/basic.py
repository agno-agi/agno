"""
Serve an Agent through Telegram
===============================

Expose one persistent Agent through AgentOS's Telegram webhook interface.
Streaming is enabled by default, and group chats only trigger the bot when it
is mentioned or when a user replies to one of its messages.

Prerequisites: TELEGRAM_TOKEN, TELEGRAM_WEBHOOK_SECRET_TOKEN, OPENAI_API_KEY, and the `agno[telegram]` extra
Run: .venvs/demo/bin/python cookbook/05_agent_os/18_telegram/basic.py
Try in Telegram: Send /start, ask "Remember that my project is Cedar", then ask "What is my project?"
"""

from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    if getenv("APP_ENV", "").lower() == "development":
        raise ValueError("Unset APP_ENV so Telegram verifies webhook requests.")
    if not getenv("TELEGRAM_WEBHOOK_SECRET_TOKEN"):
        raise ValueError(
            "Set TELEGRAM_WEBHOOK_SECRET_TOKEN and register it with Telegram."
        )
    if not getenv("TELEGRAM_TOKEN"):
        raise ValueError("Set TELEGRAM_TOKEN before starting the bot.")

    from agno.os.interfaces.telegram import Telegram

    db = SqliteDb(
        id="telegram-basic-db",
        db_file="tmp/telegram_basic.db",
    )

    telegram_assistant = Agent(
        id="telegram-assistant",
        name="Telegram Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
You are a helpful assistant on Telegram.
Keep responses concise, friendly, and easy to read in a chat.
Remember facts from earlier messages in the same conversation.
""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    agent_os = AgentOS(
        id="telegram-basic-os",
        description="AgentOS serving one persistent Telegram assistant.",
        agents=[telegram_assistant],
        interfaces=[
            Telegram(
                agent=telegram_assistant,
                prefix="/telegram",
                reply_to_mentions_only=True,
                reply_to_bot_messages=True,
            )
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
