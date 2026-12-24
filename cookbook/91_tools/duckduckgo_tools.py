"""Find the official Python tutorial with three DuckDuckGo results."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.duckduckgo import DuckDuckGoTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[DuckDuckGoTools(enable_news=False, fixed_max_results=3)],
        instructions="""\
Search for the Python tutorial and prefer the official documentation.
Give the first lesson and a link to the tutorial.
""",
    )
    agent.print_response("Where should I start learning Python?", stream=True)
