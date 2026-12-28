"""Inspect the messages, model usage and session total for a tool call."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb


def get_stock(title: str) -> str:
    """Check the sample bookstore inventory."""
    return f"{title}: 12 copies available."


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[get_stock],
        db=InMemoryDb(),
        instructions="Check get_stock once, then reply with the number of copies.",
    )
    result = agent.run(
        "How many copies of City Gardens are available?", session_id="stock"
    )
    result.raise_for_status()
    print(result.content)
    for message in result.messages or []:
        if message.role == "assistant" and message.metrics:
            print("Assistant message tokens:", message.metrics.total_tokens)
    metrics = result.metrics
    if metrics:
        print("Run tokens:", metrics.total_tokens)
        for role, models in (metrics.details or {}).items():
            for model in models:
                print(role, model.id, model.total_tokens)
        # The text-only request has no audio. Other counts depend on the model.
        print(
            "Audio input and output:",
            metrics.audio_input_tokens,
            metrics.audio_output_tokens,
        )
        print("Cache reads:", metrics.cache_read_tokens)
        print("Reasoning tokens:", metrics.reasoning_tokens)
    session = agent.get_session_metrics(session_id="stock")
    if session:
        print("Session tokens:", session.total_tokens)
