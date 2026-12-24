"""Compare two companies using a web search tool the agent can call."""

from agno.agent import Agent
from agno.models.google import Gemini
from agno.tools.websearch import WebSearchTools

finance_agent = Agent(
    name="Finance Agent",
    model=Gemini(id="gemini-3.7-flash"),
    tools=[WebSearchTools()],
    instructions="""\
Use web search to find each company's own annual report.
Compare figures for the same fiscal year and cite the reports.
If the reporting periods differ, show the dates.
""",
)

if __name__ == "__main__":
    finance_agent.print_response(
        "Compare the 2024 revenue of Ford and General Motors.", stream=True
    )
