"""Use Chat Completions with web search to find a recent story from France."""

from agno.agent import Agent
from agno.run.agent import RunContentEvent, RunErrorEvent

if __name__ == "__main__":
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model="openai-chat:gpt-5.4-mini",
        tools=[WebSearchTools()],
        instructions="""\
Use news search to find a recent story.
Include the publication date and source URL. Say if you cannot verify either.
""",
    )
    for event in agent.run("What happened in France this week?", stream=True):
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
    print()
