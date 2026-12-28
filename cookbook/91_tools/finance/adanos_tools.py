"""Compare Adanos stock sentiment over seven complete UTC days."""

from datetime import datetime, timedelta, timezone
from os import getenv
from typing import Any

from agno.agent import Agent

if __name__ == "__main__":
    if not getenv("ADANOS_API_KEY"):
        raise SystemExit("Set ADANOS_API_KEY before requesting sentiment data.")

    from agno.tools.adanos import AdanosTools, StockSource

    adanos = AdanosTools()
    end = datetime.now(timezone.utc).date() - timedelta(days=1)
    start = end - timedelta(days=6)

    def sentiment_by_source() -> dict[StockSource, dict[str, Any]]:
        """Fetch AAPL sentiment from four sources for the same seven UTC days."""
        sources: list[StockSource] = ["reddit", "x", "news", "polymarket"]
        reports = {
            source: adanos.get_stock_sentiment(
                "AAPL",
                source=source,
                start_date=start.isoformat(),
                end_date=end.isoformat(),
            )
            for source in sources
        }
        if all("error" in report for report in reports.values()):
            raise RuntimeError("No source returned sentiment data.")
        return reports

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[sentiment_by_source],
        tool_call_limit=1,
        instructions="""\
Use sentiment_by_source and compare the available scores.
Name any unavailable sources. Avoid trading recommendations.
""",
    )
    result = agent.run(f"Compare AAPL sentiment from {start} through {end} UTC.")
    result.raise_for_status()
    if not result.tools or result.tools[0].tool_call_error:
        raise RuntimeError(
            "Sentiment lookup failed. Check access to the Adanos sources."
        )
    print(result.content)
