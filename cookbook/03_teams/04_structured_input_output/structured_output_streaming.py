"""Watch a research team work and read its typed report when the run completes."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.run.team import RunCompletedEvent, RunErrorEvent, RunStartedEvent
from agno.team import Team
from agno.tools.yfinance import YFinanceTools
from pydantic import BaseModel


class StockAnalysis(BaseModel):
    symbol: str
    company_name: str
    analysis: str


class CompanyAnalysis(BaseModel):
    company_name: str
    analysis: str


class StockReport(BaseModel):
    quote: StockAnalysis
    news: CompanyAnalysis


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
    output_schema=StockReport,
    instructions="Ask both researchers for updates and combine their findings in one report.",
)
question = "Give me a brief report on NVDA."


def show_event(event):
    if isinstance(event, RunStartedEvent):
        print("Gathering price and news updates...")
    elif isinstance(event, RunCompletedEvent):
        report = event.content
        if not isinstance(report, StockReport):
            raise ValueError("The team could not produce a complete report.")
        print(f"{report.quote.company_name} ({report.quote.symbol})")
        print(report.quote.analysis)
        print(report.news.analysis)
    elif isinstance(event, RunErrorEvent):
        raise RuntimeError(event.content)


async def stream_report():
    async for event in team.arun(question, stream=True, stream_events=True):
        show_event(event)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    if parser.parse_args().use_async:
        asyncio.run(stream_report())
    else:
        for event in team.run(question, stream=True, stream_events=True):
            show_event(event)
