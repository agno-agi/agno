"""Allow two browser origins while requiring a token for private routes."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS, Authorization, CORSConfig
from fastapi import FastAPI


def app() -> FastAPI:
    agent = Agent(id="support", model="openai:gpt-6.1-terra")
    return AgentOS(
        id="browser-demo",
        agents=[agent],
        cors=CORSConfig(origins=["https://os.agno.com", "https://app.example.com"]),
        authorization=Authorization(
            verification_keys=[environ["DEMO_SIGNING_KEY"]],
            algorithm="HS256",
            verify_audience=True,
            audience="browser-demo",
        ),
        telemetry=False,
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
