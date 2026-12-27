"""Send a dictionary and a typed request through the same research agent."""

from typing import Literal

from agno.agent import Agent
from agno.tools.yfinance import YFinanceTools
from pydantic import BaseModel, Field


class AnalysisRequest(BaseModel):
    ticker: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9.-]{0,9}$")
    analysis_type: Literal["quick", "deep"] = "quick"
    include_risks: bool = True


class ResearchReport(BaseModel):
    ticker: str
    company_name: str
    summary: str
    risks: list[str]


agent_with_typed_input_output = Agent(
    name="Agent with Typed Input Output",
    model="openai:gpt-6.1-terra",
    tools=[YFinanceTools(enable_stock_fundamentals=True)],
    input_schema=AnalysisRequest,
    output_schema=ResearchReport,
    instructions="""Use Yahoo Finance to look up the requested ticker.
For a quick report give one sentence. For a deep report explain two metrics.
Only report risks supported by the data. Return an empty list when include_risks is false.
If the lookup fails, describe the missing data.""",
)

if __name__ == "__main__":
    quick = {"ticker": "AAPL", "analysis_type": "quick", "include_risks": False}
    deep = AnalysisRequest(ticker="NVDA", analysis_type="deep")

    for request in (quick, deep):
        response = agent_with_typed_input_output.run(request)
        response.raise_for_status()
        report = response.content
        if not isinstance(report, ResearchReport):
            raise SystemExit("The model did not return a research report.")
        print(report.model_dump_json(indent=2))
