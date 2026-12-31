"""Identify a landmark in a photo and look up visitor information."""

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    from agno.models.google import Gemini
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Gemini(id="gemini-3.7-flash"),
        tools=[WebSearchTools()],
        instructions="""\
Use visible details to identify the landmark. Explain any uncertainty.
If you can identify it, search for visitor hours and cite the official website.
""",
    )
    photo = Image(
        url="https://upload.wikimedia.org/wikipedia/commons/b/bf/Krakow_-_Kosciol_Mariacki.jpg"
    )
    answer = agent.run("Where is this and when can I visit?", images=[photo])
    answer.raise_for_status()
    print(answer.content)
