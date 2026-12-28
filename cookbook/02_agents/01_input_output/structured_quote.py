"""Turn a market quote into a validated Python object."""

from typing import Literal

from agno.agent import Agent
from agno.tools.yfinance import YFinanceTools
from pydantic import BaseModel, Field, model_validator


class StockAnalysis(BaseModel):
    ticker: str
    current_price: float | None = Field(gt=0, allow_inf_nan=False)
    status: Literal["available", "unavailable"]
    summary: str

    @model_validator(mode="after")
    def check_price(self) -> "StockAnalysis":
        if (self.status == "available") != (self.current_price is not None):
            raise ValueError("The quote status and price disagree.")
        return self


agent_with_structured_output = Agent(
    name="Agent with Structured Output",
    model="openai:gpt-6.1-terra",
    tools=[YFinanceTools()],
    output_schema=StockAnalysis,
    instructions="""Look up the latest quote with Yahoo Finance.
Set status to available only when you have a price.
Otherwise use null for current_price and set status to unavailable.
Summarize the result in one sentence.""",
)

if __name__ == "__main__":
    response = agent_with_structured_output.run("Get a quote for NVIDIA (NVDA).")
    response.raise_for_status()
    quote = response.content
    if not isinstance(quote, StockAnalysis):
        raise SystemExit("The model did not return a stock analysis.")
    print(quote.model_dump_json(indent=2))
    if quote.current_price is not None:
        print(f"Price of ten shares: ${quote.current_price * 10:,.2f}")
