"""Combine high reasoning effort with DuckDuckGo search using OpenRouter Responses."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.openrouter import OpenRouterResponses
    from agno.tools.duckduckgo import DuckDuckGoTools

    agent = Agent(
        model=OpenRouterResponses(id="openai/gpt-oss-120b", reasoning_effort="high"),
        tools=[
            DuckDuckGoTools(enable_search=False, fixed_max_results=5, timelimit="w")
        ],
    )

    agent.print_response(
        "Find two AI news reports from this week. Compare them and link to each source.",
        stream=True,
    )
