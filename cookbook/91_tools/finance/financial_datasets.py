"""Read a quarterly income statement with the Financial Datasets provider."""

import json
from os import getenv

from agno.agent import Agent
from agno.tools.finance import FinanceTools
from agno.tools.finance.providers import FinancialDatasets

if __name__ == "__main__":
    if not getenv("FINANCIAL_DATASETS_API_KEY"):
        raise SystemExit("Set FINANCIAL_DATASETS_API_KEY. Data requests use credits.")

    finance = FinanceTools(provider=FinancialDatasets(), all=True)
    print("Provider configuration:", finance.status())
    print("Available tools:", finance.registered_tools)
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[finance],
        tool_call_limit=2,
        instructions="""\
Use get_financials with the latest quarterly income statement.
Show the period and currency. Compute net margin only if both figures are available.
Report missing figures and provider errors instead of guessing.
""",
    )
    result = agent.run(
        "Summarize NVDA's latest quarterly revenue, net income and net margin."
    )
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped the statement lookup.")
    for call in result.tools:
        if call.tool_call_error or not call.result:
            raise RuntimeError(f"{call.tool_name} failed.")
        if error := json.loads(call.result).get("error"):
            raise RuntimeError(f"{call.tool_name}: {error}")
    print(result.content)
