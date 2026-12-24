"""Read a daily news digest and inspect the source links returned by xAI."""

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
    result = agent.run(prompt)
    result.raise_for_status()
    print(result.content)
    if result.citations and result.citations.urls:
        for source in result.citations.urls:
            print(source.title or "Source", source.url)
    else:
        print("No source links were returned.")
