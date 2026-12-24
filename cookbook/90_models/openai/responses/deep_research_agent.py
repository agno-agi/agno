"""Ask the OpenAI deep research model for a sourced report with a one-tool-call
budget."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(id="o4-mini-deep-research", max_tool_calls=1),
        instructions="""\
Research the topic using the available web search tool.
Cite each figure and state where reliable data is unavailable.
""",
    )

    agent.print_response(
        "Research the economic impact of semaglutide on healthcare systems. "
        "Include cost estimates, dates and links to primary sources."
    )
