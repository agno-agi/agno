"""Compare two providers with the same agent settings and question."""

import json
from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent
from agno.tools.finance import FinanceProvider, FinanceTools
from agno.tools.finance.providers import FinancialDatasets, YFinance


def show_snapshot(provider: FinanceProvider) -> None:
    finance = FinanceTools(
        provider=provider, include_tools=["get_quote", "get_key_metrics"]
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[finance],
        tool_call_limit=2,
        instructions="""\
Use the quote and key metrics. State the source, ticker, currency and timestamps.
Mark missing data as unavailable and surface any provider error.
""",
    )
    print("Provider:", provider.name)
    result = agent.run("Show AAPL's latest price, P/E ratio and market cap.")
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped the snapshot lookup.")
    for call in result.tools:
        if call.tool_call_error or not call.result:
            raise RuntimeError(f"{call.tool_name} failed.")
        if error := json.loads(call.result).get("error"):
            raise RuntimeError(f"{call.tool_name}: {error}")
    print(result.content)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compare", action="store_true", help="Also use Financial Datasets credits."
    )
    args = parser.parse_args()
    if args.compare and not getenv("FINANCIAL_DATASETS_API_KEY"):
        parser.error("Set FINANCIAL_DATASETS_API_KEY to compare providers.")

    show_snapshot(YFinance())
    if args.compare:
        show_snapshot(FinancialDatasets())
