"""Choose an income statement or balance sheet from Financial Datasets."""

from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--balance", action="store_true", help="Compare three annual balance sheets."
    )
    args = parser.parse_args()

    if not getenv("FINANCIAL_DATASETS_API_KEY"):
        raise SystemExit("Set FINANCIAL_DATASETS_API_KEY. Data requests use credits.")

    from agno.tools.financial_datasets import FinancialDatasetsTools

    if args.balance:
        method = "get_balance_sheets"
        question = "Compare MSFT's cash, total debt and equity for the last three annual periods."
    else:
        method = "get_income_statements"
        question = "Show AAPL's revenue and net income from the latest annual income statement."

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[FinancialDatasetsTools(include_tools=[method])],
        tool_call_limit=1,
        instructions="""\
Request the statement once, limited to the requested number of periods.
Give the ticker, period and currency. Flag missing values and failed requests.
""",
    )
    result = agent.run(question)
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped the statement lookup.")
    statement = result.tools[0]
    if (
        statement.tool_call_error
        or not statement.result
        or statement.result.startswith("Error making request")
    ):
        raise RuntimeError(
            "Statement request failed. Check the API key and available credits."
        )
    print(result.content)
