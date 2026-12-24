"""Authenticate AgentOSClient calls with the central OS security key.

Start ``_server.py`` with OS_SECURITY_KEY set, then run this file with the same
value. See lesson ``07_security`` for JWT, RBAC, and service-account
authentication.

Prerequisites: start ``_server.py`` with OS_SECURITY_KEY. Set OPENAI_API_KEY for --ask.
Run: .venvs/demo/bin/python cookbook/05_agent_os/03_python_client/06_auth.py
Try: add --ask to run a model using the same headers.
"""

import argparse
import asyncio
import os

from agno.client import AgentOSClient

BASE_URL = "http://127.0.0.1:7778"
AGENT_ID = "assistant"


async def run_authenticated_calls(ask: bool) -> None:
    """Configure the Bearer header once for all SDK operations."""
    security_key = os.getenv("OS_SECURITY_KEY")
    if not security_key:
        raise SystemExit("Set OS_SECURITY_KEY in both the server and client terminals.")
    headers = {"Authorization": f"Bearer {security_key}"}
    client = AgentOSClient(base_url=BASE_URL, headers=headers)

    config = await client.aget_config()
    print(f"Authenticated with: {config.name or config.os_id}")

    agent = await client.aget_agent(AGENT_ID)
    tools = (agent.tools or {}).get("tools") or []
    print("Available tools:", [tool["name"] for tool in tools])
    if not ask:
        return

    response = await client.run_agent(
        agent_id=AGENT_ID,
        message="Reply with one sentence confirming this authenticated request.",
    )
    response.raise_for_status()
    print(f"Authenticated run: {response.run_id}")
    print(response.content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ask", action="store_true", help="Send a paid model request after discovery."
    )
    asyncio.run(run_authenticated_calls(parser.parse_args().ask))
