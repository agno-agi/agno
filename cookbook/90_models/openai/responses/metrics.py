"""Compare the token counts for a tool request, its answer and the whole run."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses


def seats_left() -> int:
    """Return the number of seats available at the workshop."""
    return 14


if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra"),
        tools=[seats_left],
    )
    run = agent.run(
        "Check how many workshop seats are left. How many would remain if I book six?"
    )
    run.raise_for_status()
    print(run.content)

    for message in run.messages or []:
        if message.role == "assistant" and message.metrics:
            label = "Tool request" if message.tool_calls else "Answer"
            print(label, "tokens", message.metrics.total_tokens)
    if run.metrics:
        print("Run tokens", run.metrics.total_tokens)
