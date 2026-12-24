"""List one named agent or the whole collection using different scopes."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS, Authorization
from agno.team import Team
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI

OS_ID = "resource-scope-demo"


def review(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Ready for review: {step_input.input}")


def app() -> FastAPI:
    research = Agent(
        id="research-agent", name="Research Agent", model="openai:gpt-6.1-terra"
    )
    private = Agent(
        id="private-agent", name="Private Agent", model="openai:gpt-6.1-terra"
    )
    team = Team(
        id="research-team",
        name="Research Team",
        model="openai:gpt-6.1-terra",
        members=[research],
    )
    workflow = Workflow(
        id="review-workflow",
        name="Review Workflow",
        steps=[Step(name="Review", executor=review)],
    )
    authz = Authorization(
        verification_keys=[environ["DEMO_SIGNING_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
    )

    agent_os = AgentOS(
        id=OS_ID,
        agents=[research, private],
        teams=[team],
        workflows=[workflow],
        authorization=authz,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
