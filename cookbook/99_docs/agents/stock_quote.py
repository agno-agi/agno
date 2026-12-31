"""Read a typed price from a tool-backed response."""

from typing import Optional

from agno.agent import Agent
from pydantic import BaseModel, Field


class Quote(BaseModel):
    ticker: str
    price: Optional[float] = Field(
        description="Quoted price in USD, or null if unavailable"
    )


if __name__ == "__main__":
    from agno.tools.yfinance import YFinanceTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        output_schema=Quote,
        instructions="""\
Use the stock price tool and report the returned quote.
Leave the price null if the tool fails. Never estimate a missing value.
""",
    )
    result = agent.run("Look up the price of NVDA.")
    result.raise_for_status()
    if not isinstance(result.content, Quote):
        raise RuntimeError("The response did not match the quote schema.")
    quote = result.content
    if not result.tools:
        raise RuntimeError("The agent did not request a quote.")
    lookup = result.tools[-1]
    if quote.ticker != "NVDA" or (lookup.tool_args or {}).get("symbol") != quote.ticker:
        raise RuntimeError("Unexpected stock symbol.")
    if quote.price is not None and lookup.result != f"{quote.price:.4f}":
        raise RuntimeError("The price does not match the tool result.")
    print(
        quote.ticker,
        f"${quote.price:.2f}" if quote.price is not None else "No quote available",
    )
