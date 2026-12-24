"""Run the question-answering workflow and print its answer once.

Start _server.py with OPENAI_API_KEY in another terminal. Try --stream to
read the answer as the workflow's single agent step produces it.
"""

import argparse
import asyncio

from agno.client import AgentOSClient
from agno.run.agent import RunContentEvent, RunErrorEvent
from agno.run.workflow import (
    StepErrorEvent,
    WorkflowCancelledEvent,
    WorkflowCompletedEvent,
    WorkflowErrorEvent,
)


async def main(stream: bool) -> None:
    client = AgentOSClient(base_url="http://127.0.0.1:7778")
    question = "Why are some nights better for spotting meteors? Give two reasons."

    if not stream:
        run = await client.run_workflow("qa-workflow", question)
        run.raise_for_status(expected_steps=["Answer"])
        print(run.content)
        return

    printed = False
    # Finish reading the stream so the HTTP connection closes cleanly.
    completed = False
    error = None
    async for event in client.run_workflow_stream("qa-workflow", question):
        # The agent can report a failure before the workflow closes its stream.
        if isinstance(event, RunErrorEvent):
            error = event.content or "Answer failed."
        elif isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            error = event.error or "Workflow failed."
        elif isinstance(event, WorkflowCancelledEvent):
            error = "Workflow cancelled."
        elif isinstance(event, WorkflowCompletedEvent):
            completed = True
            # A step can finish without streaming any text.
            if not error and not printed and event.content:
                print(event.content, end="")
        elif isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
            printed = True
    print()
    if error:
        raise RuntimeError(error)
    if not completed:
        raise RuntimeError("The stream ended without a final result.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stream", action="store_true")
    asyncio.run(main(parser.parse_args().stream))
