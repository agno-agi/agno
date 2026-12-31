"""Read protected metadata and authorize a separate remote agent run."""

import asyncio
from os import getenv
from uuid import uuid4

from agno.agent import RemoteAgent
from agno.client import AgentOSClient


async def main() -> None:
    key = getenv("OS_SECURITY_KEY")
    if not key:
        raise SystemExit(
            "Set OS_SECURITY_KEY to the private demo key used by the server."
        )

    url = "http://127.0.0.1:7780"
    client = AgentOSClient(base_url=url, headers={"Authorization": f"Bearer {key}"})
    config = await client.aget_agent("assistant-agent")
    print("Connected to", config.name)

    # A separate wrapper does not inherit the client's discovery headers.
    agent = RemoteAgent(base_url=url, agent_id="assistant-agent")
    answer = await agent.arun(
        "Use the calculator to add 41 and 1.",
        user_id=f"reader-{uuid4()}",
        auth_token=key,
    )
    answer.raise_for_status()
    print("Authenticated run", answer.run_id, "session", answer.session_id)
    print(answer.content)


if __name__ == "__main__":
    asyncio.run(main())
