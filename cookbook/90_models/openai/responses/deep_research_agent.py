"""Request a sourced report with a budget of one built-in tool call."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", max_tool_calls=1),
        tools=[{"type": "web_search"}],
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
