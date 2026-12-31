"""Stream events from Claude and check for reasoning content."""

from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.run.agent import RunEvent

if __name__ == "__main__":
    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-6", thinking={"type": "enabled", "budget_tokens": 1024}
        )
    )
    question = "What is 25 times 37? Include a quick arithmetic check."
    for event in agent.run(question, stream=True, stream_events=True):
        if event.event == RunEvent.run_error:
            raise RuntimeError(event.content)
        if event.event == RunEvent.run_cancelled:
            raise RuntimeError(event.reason)
        if event.event == RunEvent.run_content and event.content:
            print(event.content, end="", flush=True)
        if event.event == RunEvent.run_completed:
            print(
                "\nReasoning characters returned:", len(event.reasoning_content or "")
            )
            break
    else:
        raise RuntimeError("The stream ended without a completion event.")
