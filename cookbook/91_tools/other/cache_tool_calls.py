"""Cache a price lookup while fetching news separately on each request."""

import asyncio
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.tools.websearch import WebSearchTools
from agno.tools.yfinance import YFinanceTools


class PriceTools(YFinanceTools):
    def get_current_stock_price(self, symbol: str) -> str:
        """Get the current price for a stock symbol."""
        print("Fetching price for", symbol)
        return super().get_current_stock_price(symbol)


async def main() -> None:
    with TemporaryDirectory() as directory:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[
                PriceTools(
                    include_tools=["get_current_stock_price"],
                    cache_results=True,
                    cache_dir=directory,
                    cache_ttl=60,
                ),
                WebSearchTools(enable_search=False),
            ],
            instructions="""\
Call get_current_stock_price with the symbol AAPL and search_news for Apple.
Report the price and one headline with its source.
""",
        )
        for attempt in (1, 2):
            print("Request", attempt)
            await agent.aprint_response("Give me an Apple market update.")


if __name__ == "__main__":
    asyncio.run(main())
