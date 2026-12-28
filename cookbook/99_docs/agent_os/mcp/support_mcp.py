"""Let a local MCP client ask a support agent for a customer update."""

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    support = Agent(
        id="support",
        model="openai:gpt-6.1-terra",
        instructions="""Draft a short customer update using only the supplied facts.
Do not promise a fix date or claim a message was sent.""",
        telemetry=False,
    )
    return AgentOS(agents=[support], mcp=True, telemetry=False).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
