"""Run an agent in the background and wait for its answer.

Start _server.py without OS_SECURITY_KEY.
Run: .venvs/demo/bin/python cookbook/05_agent_os/03_python_client/07_background_agent.py
"""

import asyncio

from agno.client import AgentOSClient


async def main() -> None:
    client = AgentOSClient(base_url="http://localhost:7778")
    await client.wait_until_ready()

    run = await client.run_agent(
        agent_id="assistant",
        message="How do I create an agent?",
        background=True,
        wait_for_completion=True,
        wait_timeout=300,
    )
    run.raise_for_status()
    print(run.content)


if __name__ == "__main__":
    asyncio.run(main())
