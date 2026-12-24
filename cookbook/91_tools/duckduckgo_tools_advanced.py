"""Search UK news from the past week for rail projects."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.duckduckgo import DuckDuckGoTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            DuckDuckGoTools(
                enable_search=False, region="uk-en", timelimit="w", fixed_max_results=4
            )
        ],
        instructions="""\
Search the news once. List each headline with its source, date and link.
If there are no recent stories, say so.
""",
    )
    agent.print_response("Which UK rail projects made news this week?", stream=True)
