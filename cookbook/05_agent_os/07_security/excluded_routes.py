"""Make a status endpoint public while protecting the agent list."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS, Authorization
from fastapi import FastAPI

OS_ID = "excluded-routes-demo"


def app() -> FastAPI:
    routes = FastAPI()

    @routes.get("/public/status")
    async def public_status() -> dict[str, str]:
        return {"status": "ok"}

    agent = Agent(id="demo-agent", name="Demo Agent", model="openai:gpt-6.1-terra")
    authz = Authorization(
        verification_keys=[environ["DEMO_SIGNING_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        excluded_route_paths=["/public/*"],
    )

    agent_os = AgentOS(
        id=OS_ID,
        agents=[agent],
        base_app=routes,
        authorization=authz,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
