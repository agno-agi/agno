"""Log a completed run after sending the editor's answer."""

import uvicorn
from agno.agent import Agent
from agno.hooks import hook
from agno.os import AgentOS
from agno.run.agent import RunOutput
from fastapi import FastAPI


@hook(run_in_background=True)
async def record_completion(run_output: RunOutput) -> None:
    print("Completed run", run_output.run_id)


def app() -> FastAPI:
    editor = Agent(
        id="editor", model="openai:gpt-6.1-terra", post_hooks=[record_completion]
    )
    return AgentOS(agents=[editor], telemetry=False).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
