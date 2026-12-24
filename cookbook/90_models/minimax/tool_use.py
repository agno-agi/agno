"""Search for a French rail story with MiniMax M3 and a web search tool."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.minimax import MiniMax
    from agno.tools.websearch import WebSearchTools

    # Agno does not replay all MiniMax thinking content after a tool call.
    agent = Agent(
        model=MiniMax(id="MiniMax-M3", extra_body={"thinking": {"type": "disabled"}}),
        tools=[WebSearchTools(include_tools=["web_search"], fixed_max_results=3)],
        add_datetime_to_context=True,
    )
    agent.print_response(
        "Search for one recent rail story in France. Include the publication date and source link.",
        stream=True,
    )
