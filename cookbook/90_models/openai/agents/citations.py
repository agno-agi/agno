"""Read the source titles and URLs returned by OpenAI web search."""

from agno.agent import Agent

agent = Agent(model="openai:gpt-6.1-terra", tools=[{"type": "web_search_preview"}])

if __name__ == "__main__":
    reply = agent.run(
        "Search the web for the latest image from NASA's Astronomy Picture of the Day. "
        "Describe it in one sentence and cite NASA."
    )
    reply.raise_for_status()
    print(reply.content)
    if reply.citations and reply.citations.urls:
        for source in reply.citations.urls:
            print(source.title, source.url)
    else:
        print("This answer included no web citations.")
