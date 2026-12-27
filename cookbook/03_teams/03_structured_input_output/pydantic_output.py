"""Give callers a single report type whichever researcher gets the question."""

from agno.agent import Agent
from agno.team import Team, TeamMode
from agno.tools.websearch import WebSearchTools
from pydantic import BaseModel


class StockReport(BaseModel):
    symbol: str
    company_name: str
    analysis: str


prices = Agent(
    name="Prices",
    model="openai:gpt-6.1-terra",
    role="Search for a recent stock quote. Include the source and date.",
    tools=[WebSearchTools()],
    output_schema=StockReport,
)
news = Agent(
    name="News",
    model="openai:gpt-6.1-terra",
    role="Search for company news. Include the source and date.",
    tools=[WebSearchTools()],
    output_schema=StockReport,
)
team = Team(
    model="openai:gpt-6.1-terra",
    mode=TeamMode.route,
    members=[prices, news],
    output_schema=StockReport,
)

if __name__ == "__main__":
    result = team.run("Find the latest available closing price for NVDA.")
    result.raise_for_status()
    report = result.content
    if not isinstance(report, StockReport):
        raise ValueError("The researcher could not produce a stock report.")
    print(f"{report.company_name} ({report.symbol})")
    print(report.analysis)
