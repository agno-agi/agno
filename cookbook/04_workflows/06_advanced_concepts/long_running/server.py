"""Serve a two-step content workflow on loopback for the WebSocket examples."""

import asyncio

import uvicorn
from agno.db.in_memory import InMemoryDb
from agno.os import AgentOS
from agno.workflow import Step, StepInput, StepOutput, Workflow


async def write_title(step_input: StepInput) -> StepOutput:
    # Leave time for a client to disconnect before the first step finishes.
    await asyncio.sleep(0.5)
    return StepOutput(content=f"How to {step_input.input}")


async def suggest_path(step_input: StepInput) -> StepOutput:
    # A reconnect during this step gets buffered events, then live ones.
    await asyncio.sleep(1.5)
    title = step_input.previous_step_content
    slug = "-".join(title.lower().split())
    return StepOutput(content=f"{title}\nSuggested path: /guides/{slug}")


workflow = Workflow(
    id="content-creation-workflow",
    name="Content Creation Workflow",
    db=InMemoryDb(),
    steps=[
        Step(name="Write title", executor=write_title),
        Step(name="Suggest path", executor=suggest_path),
    ],
)
app = AgentOS(workflows=[workflow], telemetry=False).get_app()

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=7777)
