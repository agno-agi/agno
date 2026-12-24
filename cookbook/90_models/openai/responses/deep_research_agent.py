"""Request a sourced report with a budget of one built-in tool call."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        default="gpt-6.1-terra",
        help="A Responses model with web search access.",
    )
    model_id = parser.parse_args().model

    # Agno supplies web_search_preview automatically for deep-research models.
    tools = None if "deep-research" in model_id else [{"type": "web_search"}]
    agent = Agent(
        model=OpenAIResponses(id=model_id, max_tool_calls=1),
        tools=tools,
        instructions="""\
Research the topic using the available web search tool.
Cite each figure and state where reliable data is unavailable.
""",
    )

    result = agent.run(
        "Research weekday ridership on the London Underground in 2023. "
        "Give the measurement period and cite Transport for London."
    )
    result.raise_for_status()
    print(result.content)
    if result.citations and result.citations.urls:
        for source in result.citations.urls:
            print(source.title, source.url)
    else:
        print("No web citations were returned.")
