"""Compare assistant message and run token counts during a tool call."""


def seats_left() -> int:
    """Return the number of seats still available at the workshop."""
    return 14


if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.groq import Groq

    agent = Agent(
        model=Groq(id="openai/gpt-oss-120b"),
        tools=[seats_left],
    )
    question = "Check the seats left at the workshop. How many remain if I book six?"
    response = agent.run(question)
    response.raise_for_status()
    print(response.content)

    if not response.tools:
        print("The model answered without calling the seat lookup.")
    for message in response.messages or []:
        if message.role == "assistant" and message.metrics:
            label = "Tool request" if message.tool_calls else "Answer"
            print(label, "tokens", message.metrics.total_tokens)
    if response.metrics:
        print("Run tokens", response.metrics.total_tokens)
