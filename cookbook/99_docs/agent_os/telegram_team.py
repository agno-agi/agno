"""Ask a Telegram team to turn a research question into a short explanation."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.team import Team
from fastapi import FastAPI


def create_app() -> FastAPI:
    from _telegram import check_telegram_settings
    from agno.os.interfaces.telegram import Telegram

    check_telegram_settings()
    researcher = Agent(
        name="Researcher",
        role="Explain the facts behind a question and flag any uncertainty.",
        model="openai:gpt-6.1-terra",
    )
    writer = Agent(
        name="Writer",
        role="Turn the researcher's notes into a short explanation with one example.",
        model="openai:gpt-6.1-terra",
    )
    team = Team(
        id="telegram-explainers",
        name="Telegram Explainers",
        model="openai:gpt-6.1-terra",
        members=[researcher, writer],
        instructions="""Ask the Researcher for background, then give the notes to the Writer.
Return the explanation in two short paragraphs suitable for a phone screen.""",
        db=SqliteDb(db_file="tmp/telegram_explainers.db"),
        add_history_to_context=True,
        num_history_runs=3,
    )
    return AgentOS(teams=[team], interfaces=[Telegram(team=team)]).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app, factory=True, host="127.0.0.1", port=7777)
