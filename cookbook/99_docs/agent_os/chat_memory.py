"""Remember an explicitly shared preference across Telegram or WhatsApp sessions."""

import argparse

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager
from agno.os import AgentOS
from agno.tools.websearch import WebSearchTools
from fastapi import FastAPI


def create_app(channel: str) -> FastAPI:
    if channel not in {"telegram", "whatsapp"}:
        raise ValueError("Choose telegram or whatsapp.")

    if channel == "telegram":
        from _telegram import check_telegram_settings

        check_telegram_settings()

    # Each platform has its own user identifiers and memory store.
    db = SqliteDb(db_file=f"tmp/{channel}_preferences.db")
    manager = MemoryManager(
        db=db,
        model="openai:gpt-6.1-terra",
        memory_capture_instructions="Save only hobbies and preferences the user asks to remember.",
    )
    assistant = Agent(
        id=f"{channel}-preferences",
        name="Hobby Assistant",
        db=db,
        model="openai:gpt-6.1-terra",
        memory_manager=manager,
        enable_agentic_memory=True,
        add_memories_to_context=True,
        tools=[WebSearchTools()],
        instructions="""Suggest an activity based on the user's interests.
Save a preference only when asked. If no interests are known, ask about a hobby.
Use web search only for public resources the user requests, without personal details.""",
    )
    if channel == "telegram":
        from agno.os.interfaces.telegram import Telegram

        return AgentOS(
            agents=[assistant], interfaces=[Telegram(agent=assistant)]
        ).get_app()

    from agno.os.interfaces.whatsapp import Whatsapp

    return AgentOS(agents=[assistant], interfaces=[Whatsapp(agent=assistant)]).get_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("channel", choices=["telegram", "whatsapp"])
    args = parser.parse_args()
    uvicorn.run(create_app(args.channel), host="127.0.0.1", port=7777)
