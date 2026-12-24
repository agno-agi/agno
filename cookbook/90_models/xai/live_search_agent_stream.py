"""Stream a daily news digest using xAI’s hosted search tool."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.xai import xAIResponses

    agent = Agent(
        model=xAIResponses(id="grok-4.6"),
        tools=[{"type": "web_search"}],
    )
    prompt = (
        "Search the web for two international news stories from the past 24 hours. "
        "Include each publication date and cite the original reporting."
    )
    agent.print_response(prompt, stream=True)
