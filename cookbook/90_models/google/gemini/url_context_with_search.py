"""Combine a specific URL with current Google Search results in one Gemini request."""

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    agent = Agent(model=Gemini(id="gemini-3.7-flash", search=True, url_context=True))

    agent.print_response(
        "Summarize https://docs.agno.com/ and find the latest Agno release notes.",
        stream=True,
    )
