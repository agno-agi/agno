"""Let Alice run Math Helper through Super Agent using a managed role."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, Authorization, OSManager
from fastapi import FastAPI


def create_os() -> AgentOS:
    model = OpenAIResponses(id="gpt-6.1-terra")
    math_helper = Agent(
        id="math-helper",
        name="Math Helper",
        model=model,
        instructions="""\
Calculate the requested result.
Show the calculation on one line.
""",
    )

    authorization = Authorization(
        verification_keys=[environ["JWT_VERIFICATION_KEY"]],
        algorithm="HS256",
        audience="manager-access-demo",
        verify_audience=True,
        # The managed role decides alone. Without this, the scopes on a token count too.
        trust_token_scopes=False,
    )
    authorization.define_role(
        "manager-user",
        [
            "teams:superagent:run",
            "teams:superagent:read",
            "agents:math-helper:run",
            "agents:math-helper:read",
            "config:read",
            "sessions:read",
        ],
    )
    authorization.assign("alice", "manager-user")

    return AgentOS(
        id="manager-access-demo",
        db=SqliteDb(db_file="tmp/manager-access.db"),
        agents=[math_helper],
        authorization=authorization,
        user_isolation=True,
        manager=OSManager(model=model, access_docs=False),
    )


def app() -> FastAPI:
    return create_os().get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
