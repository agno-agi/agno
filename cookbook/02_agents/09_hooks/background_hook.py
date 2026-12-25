"""Check a reply before returning it and log the run ID in a separate hook."""

from agno.agent import Agent
from agno.exceptions import OutputCheckError
from agno.hooks import hook
from agno.run.agent import RunOutput


def check_reply(run_output: RunOutput) -> None:
    if not isinstance(run_output.content, str) or not run_output.content.strip():
        raise OutputCheckError("The reply was empty.")
    print("Reply checked")


@hook(run_in_background=True)
def record_run(run_output: RunOutput) -> None:
    print("Recorded run", run_output.run_id)


def app():
    from agno.os import AgentOS

    agent = Agent(
        id="editor",
        model="openai:gpt-6.1-terra",
        instructions="Turn the notes into one complete sentence.",
        post_hooks=[check_reply, record_run],
    )
    return AgentOS(agents=[agent]).get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
