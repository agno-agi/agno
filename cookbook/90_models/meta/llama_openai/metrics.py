"""Compare assistant message and run token counts, then check the streaming session."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb


def seats_left() -> int:
    """Return the number of seats still available at the workshop."""
    return 14


if __name__ == "__main__":
    from agno.models.meta import LlamaOpenAI

    agent = Agent(
        model=LlamaOpenAI(id="Llama-4-Maverick-17B-128E-Instruct-FP8"),
        tools=[seats_left],
        db=InMemoryDb(),
    )
    question = "Check the seats left at the workshop. How many remain if I book six?"
    agent.print_response(question, stream=True)
    response = agent.get_last_run_output()
    if response is None:
        raise RuntimeError("No completed run was saved.")
    response.raise_for_status()

    for message in response.messages or []:
        if message.role == "assistant" and message.metrics:
            label = "Tool request" if message.tool_calls else "Answer"
            print(label, "tokens", message.metrics.total_tokens)
    if response.metrics:
        print("Run tokens", response.metrics.total_tokens)
    session = agent.get_session_metrics()
    if session:
        print("Session tokens", session.total_tokens)
