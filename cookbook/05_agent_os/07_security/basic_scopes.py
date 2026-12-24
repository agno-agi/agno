"""Compare a reader, a runner and an admin with audience-checked JWTs."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS, Authorization
from fastapi import FastAPI

OS_ID = "security-demo"


def app() -> FastAPI:
    agent = Agent(
        id="security-agent", name="Security Agent", model="openai:gpt-6.1-terra"
    )
    authz = Authorization(
        verification_keys=[environ["DEMO_SIGNING_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
    )

    agent_os = AgentOS(
        id=OS_ID,
        agents=[agent],
        authorization=authz,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
