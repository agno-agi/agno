"""Collect typed responses from different members and print a ticker digest."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.team import Team, TeamMode
from agno.tools.yfinance import YFinanceTools
from pydantic import BaseModel


class StockAnalysis(BaseModel):
    symbol: str
    company_name: str
    analysis: str


class CompanyAnalysis(BaseModel):
    company_name: str
    analysis: str


prices = Agent(
    name="Prices",
    model="openai:gpt-6.1-terra",
    role="Look up a ticker's latest price and any analyst recommendations.",
    tools=[YFinanceTools(enable_stock_price=True, enable_analyst_recommendations=True)],
    output_schema=StockAnalysis,
)
news = Agent(
    name="News",
    model="openai:gpt-6.1-terra",
    role="Summarize recent company headlines and business updates.",
    tools=[
        YFinanceTools(
            enable_stock_price=False, enable_company_info=True, enable_company_news=True
        )
    ],
    output_schema=CompanyAnalysis,
)
team = Team(
    model="openai:gpt-6.1-terra",
    members=[prices, news],
    mode=TeamMode.route,
    instructions="""\
Route quote requests to Prices.
Route company updates to News.
""",
)

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("tickers", nargs="*", default=["NVDA"])
    args = parser.parse_args()

    for ticker in args.tickers:
        questions = [
            f"Look up the latest quote for {ticker}.",
            f"Summarize company updates for {ticker}.",
        ]
        for question in questions:
            result = team.run(question)
            result.raise_for_status()
            report = result.content
            if isinstance(report, StockAnalysis):
                print(f"{report.symbol} · {report.analysis}")
            elif isinstance(report, CompanyAnalysis):
                print(f"{report.company_name} · {report.analysis}")
            else:
                print(f"No structured result for {ticker}. Received {report}")
