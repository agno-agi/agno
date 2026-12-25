"""Ground a Gemini answer with Google's built-in search tool."""

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    agent = Agent(model=Gemini(id="gemini-3.7-flash", search=True))
    prompt = "What are the latest developments in AI this week? Include links."
    agent.print_response(prompt)
