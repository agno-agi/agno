"""Pass a sales report to a remote workflow and stream the answer step."""

import asyncio
from argparse import ArgumentParser
from os import getenv
from uuid import uuid4

from agno.client import AgentOSClient
from agno.run.agent import RunContentEvent, RunErrorEvent
from agno.run.workflow import StepErrorEvent, WorkflowCompletedEvent, WorkflowErrorEvent
from agno.workflow import RemoteWorkflow


async def main(auth: bool) -> None:
    key = getenv("OS_SECURITY_KEY") if auth else None
    if auth and not key:
        raise SystemExit(
            "Set OS_SECURITY_KEY to the private demo key used by the server."
        )
    url = "http://127.0.0.1:7780"
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    config = await AgentOSClient(base_url=url, headers=headers).aget_workflow(
        "qa-workflow"
    )
    print("Connected to", config.name)

    workflow = RemoteWorkflow(base_url=url, workflow_id="qa-workflow")
    user_id = f"reader-{uuid4()}"
    response = await workflow.arun(
        {"question": "Calculate the total sales.", "period": "Q4", "sales": [120, 80]},
        user_id=user_id,
        auth_token=key,
    )
    response.raise_for_status()
    if not response.session_id:
        raise RuntimeError("The workflow returned no session ID.")
    print("Workflow session", response.session_id)
    print(response.content)

    saw_text = False
    async for event in workflow.arun(
        "If Q4 sales were 200 and costs were 140, calculate Q4 profit.",
        session_id=response.session_id,
        user_id=user_id,
        stream=True,
        stream_events=True,
        auth_token=key,
    ):
        if isinstance(event, RunContentEvent) and event.content:
            saw_text = True
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content or "Answer step failed.")
        elif isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error or "Remote workflow failed.")
        elif isinstance(event, WorkflowCompletedEvent):
            if not saw_text and event.content:
                print(event.content, end="")
            print("\nWorkflow run", event.run_id)
            return
    raise RuntimeError("The workflow stream ended without completion.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--auth", action="store_true", help="Use OS_SECURITY_KEY.")
    asyncio.run(main(parser.parse_args().auth))
