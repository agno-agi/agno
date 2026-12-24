"""Check a national park road opening with Groq's built-in browser search."""

from agno.agent import Agent
from agno.models.groq import Groq

if __name__ == "__main__":
    agent = Agent(
        model=Groq(id="openai/gpt-oss-20b"), tools=[{"type": "browser_search"}]
    )

    agent.print_response(
        "Is Going-to-the-Sun Road open to the public today? Cite the park website."
    )
