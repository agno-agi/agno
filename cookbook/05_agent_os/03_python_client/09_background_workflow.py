"""Inspect failed workflow steps before using the result.

Start _server.py without OS_SECURITY_KEY.
Run: .venvs/demo/bin/python cookbook/05_agent_os/03_python_client/09_background_workflow.py
"""

import asyncio

from agno.client import AgentOSClient


async def main() -> None:
    client = AgentOSClient(base_url="http://localhost:7778")
    run = await client.run_workflow(
        workflow_id="qa-workflow",
        message="When should I use a workflow?",
        background=True,
        wait_for_completion=True,
        wait_timeout=2400,
    )
    for step in run.failed_steps:
        print(step.step_name, step.error)
    run.raise_for_status()
    print(run.content)


if __name__ == "__main__":
    asyncio.run(main())
