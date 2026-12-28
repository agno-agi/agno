"""Compare sync and async discovery for the assistant served by basic.py."""

import asyncio

from agno.client.a2a import A2AClient, AgentCard

AGENT_URL = "http://127.0.0.1:7779/a2a/agents/a2a-assistant"
CARD_URL = f"{AGENT_URL}/.well-known/agent-card.json"


def show_card(card: AgentCard, label: str) -> None:
    """Print stable discovery fields."""
    protocol_versions = [
        interface.get("protocolVersion") for interface in card.interfaces
    ]
    skill_ids = [skill.get("id") for skill in card.skills]
    print(f"{label} name: {card.name}")
    print(f"{label} description: {card.description}")
    print(f"{label} version: {card.version}")
    print(f"{label} endpoint: {card.url}")
    print(f"{label} protocol versions: {protocol_versions}")
    print(f"{label} skills: {skill_ids}")


if __name__ == "__main__":
    a2a_client = A2AClient(AGENT_URL, timeout=30)
    print(f"Card route: {CARD_URL}")
    sync_card = a2a_client.get_agent_card()
    if sync_card is None:
        raise SystemExit("No card found. Start basic.py and check the agent ID.")
    show_card(sync_card, "Sync")

    async_card = asyncio.run(a2a_client.aget_agent_card())
    if async_card is None:
        raise SystemExit(f"No card found at {CARD_URL}")
    show_card(async_card, "Async")
