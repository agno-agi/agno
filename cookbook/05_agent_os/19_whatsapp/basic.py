"""
Serve an Agent on WhatsApp
==========================

Mount one Agent on AgentOS's WhatsApp interface. The interface verifies Meta
webhooks, maps each phone number to a persistent session, and sends the Agent's
response back through the WhatsApp Cloud API.

Prerequisites: OPENAI_API_KEY and the four WHATSAPP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/19_whatsapp/basic.py
Try: GET http://127.0.0.1:7777/whatsapp/status, then message the configured number
"""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.whatsapp import Whatsapp

    for name in (
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_VERIFY_TOKEN",
        "WHATSAPP_APP_SECRET",
    ):
        if not getenv(name, "").strip():
            raise ValueError(f"Set {name} before starting the WhatsApp server.")

    db = SqliteDb(
        id="whatsapp-basic-db",
        db_file="tmp/whatsapp_basic.db",
    )

    assistant = Agent(
        id="whatsapp-assistant",
        name="WhatsApp Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        add_history_to_context=True,
        num_history_runs=3,
        instructions="""\
You are chatting with the user on WhatsApp.
Keep responses conversational, concise, and easy to read on a phone.
""",
    )

    agent_os = AgentOS(
        id="whatsapp-basic-os",
        description="A minimal AgentOS exposed through the WhatsApp interface.",
        agents=[assistant],
        interfaces=[Whatsapp(agent=assistant)],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
