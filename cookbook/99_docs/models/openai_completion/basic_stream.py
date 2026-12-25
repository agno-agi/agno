"""Read a Chat Completions answer as the text arrives."""

from agno.agent import Agent
from agno.run.agent import RunContentEvent, RunErrorEvent

if __name__ == "__main__":
    agent = Agent(model="openai-chat:gpt-5.4-mini")
    for event in agent.run(
        "Write a two-sentence mystery about a locked library.", stream=True
    ):
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
    print()
