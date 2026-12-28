"""Stream events from GPT-5.6 Sol and check for reasoning content."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.run.agent import RunEvent

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(
            id="gpt-5.6-sol", reasoning_effort="low", reasoning_summary="auto"
        )
    )
    question = "Which factors most influenced the Treaty of Versailles in 1919?"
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
