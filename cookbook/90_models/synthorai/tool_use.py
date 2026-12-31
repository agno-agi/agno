"""Use Synthorai and web search to find recent news from France."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.synthorai import Synthorai
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Synthorai(id="claude-opus-5"),
        tools=[WebSearchTools(enable_search=False, fixed_max_results=5, timelimit="w")],
    )

    agent.print_response(
        "Find two news reports from France this week. Give each date, source URL and a one-sentence summary.",
        stream=True,
    )
