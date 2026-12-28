"""Compare past tool calls in a weather request with the full session history."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses


def weather(city: str) -> str:
    """Look up a fictional forecast."""
    return {"Tokyo": "Rain", "Delhi": "Sun", "Paris": "Clouds"}.get(city, "Unknown")


agent = Agent(
    # Replay the filtered history explicitly on each request.
    model=OpenAIResponses(id="gpt-6.1-terra", store=False),
    db=InMemoryDb(),
    tools=[weather],
    instructions="Call weather once for the requested city and report the forecast.",
    add_history_to_context=True,
    num_history_runs=3,
    max_tool_calls_from_history=1,
)

if __name__ == "__main__":
    for city in ("Tokyo", "Delhi", "Paris"):
        response = agent.run(f"How is the weather in {city}?", session_id="trip")
        response.raise_for_status()
        history = sum(
            len(message.tool_calls or [])
            for message in response.messages or []
            if message.from_history
        )
        stored = agent.get_session_messages(session_id="trip")
        total = sum(len(message.tool_calls or []) for message in stored or [])
        print(city, response.content)
        print(
            f"Past calls in context {history}, calls this turn {len(response.tools or [])}, stored calls {total}"
        )
