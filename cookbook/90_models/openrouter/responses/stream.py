"""Stream an OpenRouter response with reasoning enabled."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.openrouter import OpenRouterResponses

    agent = Agent(
        model=OpenRouterResponses(id="openai/gpt-oss-20b", reasoning={"enabled": True})
    )

    agent.print_response(
        "A train departs at 09:35 and arrives 125 minutes later. Give the arrival time and one line of arithmetic.",
        stream=True,
    )
