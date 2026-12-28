"""Use analyst tools to compare quarterly results with filings and events."""

import json

from agno.agent import Agent
from agno.tools.finance import FinanceTools

if __name__ == "__main__":
    finance = FinanceTools(provider="yfinance", all=True)
    print("Available tools:", finance.registered_tools)
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[finance],
        tool_call_limit=5,
        instructions="""\
Use the income statements, insider trades, earnings and SEC filings tools.
Label each quarter and currency. Divide net income by revenue for net margin.
Use N/A for missing fields. Distinguish past earnings from scheduled dates.
""",
    )
    result = agent.run(
        "Show NVDA's revenue and net margin over the last four quarters. "
        "Include the latest insider transaction, next earnings date if available "
        "and a link to the latest 8-K."
    )
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped the analyst tools.")
    for call in result.tools:
        if call.tool_call_error or not call.result:
            raise RuntimeError(f"{call.tool_name} failed.")
        if error := json.loads(call.result).get("error"):
            raise RuntimeError(f"{call.tool_name}: {error}")
    print(result.content)
