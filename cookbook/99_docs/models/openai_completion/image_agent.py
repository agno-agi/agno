"""Identify a bridge from a photo and look for a recent update about it."""

from agno.agent import Agent
from agno.media import Image
from agno.run.agent import RunContentEvent, RunErrorEvent

if __name__ == "__main__":
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model="openai-chat:gpt-5.4-mini",
        tools=[WebSearchTools()],
        instructions="""\
Identify the bridge from two visible clues. Say if you are unsure.
If you recognize it, search for recent news and include the date and source URL.
Distinguish details in the photo from information in the news.
""",
    )
    photo = Image(
        url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
    )
    for event in agent.run(
        "Which bridge is this? What is new there?", images=[photo], stream=True
    ):
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
    print()
