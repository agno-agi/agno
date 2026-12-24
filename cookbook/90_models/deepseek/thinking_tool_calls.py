"""Use DeepSeek thinking mode to connect the results of two local tools."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek


def workshop_room() -> str:
    """Look up the room reserved for the workshop."""
    return "Birch"


def room_capacity(room: str) -> int:
    """Return the seating capacity of a named room."""
    return {"birch": 24, "cedar": 12}[room.lower()]


if __name__ == "__main__":
    agent = Agent(
        model=DeepSeek(id="deepseek-v4-pro", use_thinking=True),
        tools=[workshop_room, room_capacity],
    )
    agent.print_response(
        "Find the workshop room, then check its capacity. "
        "Can 18 attendees each bring one guest? Explain the seat count.",
        stream=True,
    )
