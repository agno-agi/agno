"""Find one recent AI safety headline and give the reader a link to check."""

from agno.agent import Agent
from agno.tools.duckduckgo import DuckDuckGoTools

agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[DuckDuckGoTools(enable_search=False, fixed_max_results=3, timelimit="w")],
    instructions="""\
Use the news search tool to find a relevant story from the past week.
Summarize it in one sentence and include its publication date and source URL.
If there is no matching story, say so.
""",
)

if __name__ == "__main__":
    agent.print_response("What happened in AI safety this week?", stream=True)
