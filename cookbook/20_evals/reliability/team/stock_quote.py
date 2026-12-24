"""Verify which ticker a teammate looked up using a table of sample prices."""

from typing import Literal

from agno.agent import Agent
from agno.eval.reliability import ReliabilityEval
from agno.team import Team


def get_stock_price(symbol: Literal["ACME", "NOVA"]) -> str:
    """Return the fictional closing price in US dollars for a ticker."""
    return {"ACME": "42.50", "NOVA": "27.25"}[symbol]


analyst = Agent(
    name="Analyst",
    role="Look up sample prices with get_stock_price.",
    model="openai:gpt-6.1-terra",
    tools=[get_stock_price],
)
team = Team(
    model="openai:gpt-6.1-terra",
    members=[analyst],
    show_members_responses=True,
    instructions="Delegate the price lookup to the analyst and report the ticker and price.",
)

if __name__ == "__main__":
    response = team.run("What was the sample closing price of NOVA?")
    response.raise_for_status()
    print("Answer:", response.content)

    evaluation = ReliabilityEval(
        team_response=response,
        expected_tool_calls=["delegate_task_to_member", "get_stock_price"],
        expected_tool_call_arguments={"get_stock_price": {"symbol": "NOVA"}},
        telemetry=False,
    )
    evaluation.run(print_results=True)
