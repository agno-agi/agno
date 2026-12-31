"""Check a national park road opening with Groq's built-in browser search."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.groq import Groq

    agent = Agent(
        model=Groq(id="openai/gpt-oss-20b"), tools=[{"type": "browser_search"}]
    )

    agent.print_response(
        "Use browser search to check the latest Going-to-the-Sun Road update on nps.gov. Give its date and link.",
        stream=True,
    )
