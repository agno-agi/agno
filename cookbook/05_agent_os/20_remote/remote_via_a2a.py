"""Discover two A2A peers and start a fresh conversation with each."""

import asyncio

from agno.agent import RemoteAgent


async def run_a2a_agents() -> None:
    """Inspect the Agno peer, then call both A2A servers."""
    agno_a2a_agent = RemoteAgent(
        base_url="http://127.0.0.1:7781/a2a/agents/a2a-assistant",
        agent_id="a2a-assistant",
        protocol="a2a",
    )
    adk_a2a_agent = RemoteAgent(
        base_url="http://127.0.0.1:8001",
        agent_id="facts_agent",
        protocol="a2a",
    )
    config = await agno_a2a_agent.get_agent_config()
    print(f"Agno A2A Agent: {config.id} ({config.name})")
    print(config.description)
    adk_config = await adk_a2a_agent.get_agent_config()
    print(f"Google ADK Agent: {adk_config.id} ({adk_config.name})")

    agno_response = await agno_a2a_agent.arun(
        "Use the calculator to add 19 and 23.",
    )
    agno_response.raise_for_status()
    print(f"\nAgno A2A run: {agno_response.run_id}")
    print(agno_response.content)

    adk_response = await adk_a2a_agent.arun(
        "Share one durable fact about Saturn.",
    )
    adk_response.raise_for_status()
    print(f"\nGoogle ADK A2A run: {adk_response.run_id}")
    print(adk_response.content)


if __name__ == "__main__":
    asyncio.run(run_a2a_agents())
