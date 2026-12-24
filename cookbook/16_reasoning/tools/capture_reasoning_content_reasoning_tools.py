"""Measure reasoning content in a run and the final stream event."""

from agno.agent import Agent
from agno.run.agent import RunEvent
from agno.tools.reasoning import ReasoningTools

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[ReasoningTools(add_instructions=True)],
    )
    question = "Use the tools to check the sum of the integers from 1 to 10."

    print("Single response")
    response = agent.run(question)
    response.raise_for_status()
    print(response.content)
    print("Reasoning characters returned:", len(response.reasoning_content or ""))

    print("Streamed response")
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
