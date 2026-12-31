"""
Show Agent Reasoning on WhatsApp
================================

Enable the WhatsApp interface's show_reasoning option. The interface sends
available reasoning content as a separate formatted message before sending the
Agent's final response.

Prerequisites: OPENAI_API_KEY and the four WHATSAPP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/19_whatsapp/reasoning_agent.py
Try: Ask the bot to compare annual revenue for two public companies.
"""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.whatsapp import Whatsapp
    from agno.tools.reasoning import ReasoningTools
    from agno.tools.yfinance import YFinanceTools

    for name in (
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_VERIFY_TOKEN",
        "WHATSAPP_APP_SECRET",
    ):
        if not getenv(name, "").strip():
            raise ValueError(f"Set {name} before starting the WhatsApp server.")

    db = SqliteDb(
        id="whatsapp-reasoning-db",
        db_file="tmp/whatsapp_reasoning.db",
    )

    finance_agent = Agent(
        id="whatsapp-reasoning-agent",
        name="WhatsApp Reasoning Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[
            ReasoningTools(add_instructions=True),
            YFinanceTools(),
        ],
        instructions="""\
Compare the requested companies using current financial data.
Summarize the evidence briefly. Cite the period and currency for every figure.
""",
        add_datetime_to_context=True,
    )

    agent_os = AgentOS(
        id="whatsapp-reasoning-os",
        description="An AgentOS that exposes reasoning through WhatsApp messages.",
        agents=[finance_agent],
        interfaces=[
            Whatsapp(
                agent=finance_agent,
                show_reasoning=True,
            )
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
