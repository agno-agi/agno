"""Edit release notes over HTTP and save revisions in a local session."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(db_file="tmp/releases.db")
    editor = Agent(
        id="release-editor",
        model="openai:gpt-6.1-terra",
        instructions="""Edit release notes for clarity.
Preserve dates and version numbers.""",
        db=db,
        add_history_to_context=True,
    )
    return AgentOS(agents=[editor], db=db).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
