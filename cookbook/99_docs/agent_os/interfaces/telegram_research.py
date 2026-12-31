"""Compare two options in Telegram with reasoning tools and DuckDuckGo search."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    from _telegram import check_telegram_settings
    from agno.os.interfaces.telegram import Telegram
    from agno.tools.duckduckgo import DuckDuckGoTools
    from agno.tools.reasoning import ReasoningTools

    check_telegram_settings()
    researcher = Agent(
        id="telegram-researcher",
        name="Telegram Researcher",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_file="tmp/telegram_researcher.db"),
        tools=[ReasoningTools(add_instructions=True), DuckDuckGoTools()],
        instructions="""Use the reasoning tools to choose two criteria for the comparison.
Search for evidence and return one short bullet per option with a source link.
Explain which tradeoff matters most for the user's situation.""",
        add_datetime_to_context=True,
    )
    return AgentOS(
        agents=[researcher], interfaces=[Telegram(agent=researcher)]
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app, factory=True, host="127.0.0.1", port=7777)
