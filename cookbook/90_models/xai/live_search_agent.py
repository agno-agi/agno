"""Read a daily news digest and inspect the source links returned by xAI."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.xai import xAIResponses

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--x-search", action="store_true", help="Also allow hosted search on X."
    )
    tools = [{"type": "web_search"}]
    if parser.parse_args().x_search:
        tools.append({"type": "x_search"})

    agent = Agent(
        model=xAIResponses(id="grok-4.6"),
        tools=tools,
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
