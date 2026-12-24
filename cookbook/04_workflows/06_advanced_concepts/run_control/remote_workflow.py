"""Compare a complete answer with streamed text from a running AgentOS workflow."""

import asyncio
import os

from agno.run.agent import RunContentEvent, RunErrorEvent
from agno.run.workflow import StepErrorEvent, WorkflowCompletedEvent, WorkflowErrorEvent
from agno.workflow import RemoteWorkflow


async def main() -> None:
    workflow = RemoteWorkflow(
        base_url=os.getenv("AGNO_REMOTE_BASE_URL", "http://127.0.0.1:7780"),
        workflow_id=os.getenv("AGNO_REMOTE_WORKFLOW_ID", "qa-workflow"),
    )

    answer = await workflow.arun(input="What is a Python generator?")
    answer.raise_for_status()
    print("Complete answer:", answer.content)

    print("Streamed answer:")
    async for event in workflow.arun(
        input="Give a short example of a Python generator.",
        stream=True,
        stream_events=True,
    ):
        # Completion events can repeat the full answer after the text chunks.
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        elif isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
        elif isinstance(event, WorkflowCompletedEvent):
            print()


if __name__ == "__main__":
    asyncio.run(main())
