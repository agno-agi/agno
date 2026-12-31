"""Discover the agents, teams and workflows served by _server.py.

No model key is needed. Try --async for the asynchronous client.
"""

import argparse
import asyncio

from agno.client import AgentOSClient

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    args = parser.parse_args()

    client = AgentOSClient(base_url="http://127.0.0.1:7778")
    config = (
        asyncio.run(client.aget_config()) if args.use_async else client.get_config()
    )

    print("Connected to:", config.name or config.os_id)
    print("Agents:", [agent.id for agent in config.agents])
    print("Teams:", [team.id for team in config.teams])
    print("Workflows:", [workflow.id for workflow in config.workflows])
