"""Delegate two calculations to members with different Python tools."""

from agno.agent import Agent
from agno.team import Team, TeamMode


def future_value(principal: float, annual_percent: float, years: int) -> str:
    """Calculate a balance in dollars with monthly compounding."""
    if principal < 0 or annual_percent < 0 or years < 1:
        raise ValueError("Use nonnegative amounts and rates and at least one year.")
    balance = principal * (1 + annual_percent / 1200) ** (years * 12)
    return f"${balance:,.2f}"


def monthly_payment(principal: float, annual_percent: float, years: int) -> str:
    """Calculate a fixed monthly loan payment in dollars."""
    if principal < 0 or annual_percent < 0 or years < 1:
        raise ValueError("Use nonnegative amounts and rates and at least one year.")
    rate = annual_percent / 1200
    months = years * 12
    payment = (
        principal / months
        if rate == 0
        else principal * rate / (1 - (1 + rate) ** -months)
    )
    return f"${payment:,.2f}"


savings = Agent(
    name="Savings calculator",
    id="savings",
    model="openai:gpt-6.1-terra",
    role="Use future_value to calculate the balance with monthly compounding.",
    tools=[future_value],
)
loans = Agent(
    name="Loan calculator",
    id="loans",
    model="openai:gpt-6.1-terra",
    role="Use monthly_payment to find the fixed monthly loan payment.",
    tools=[monthly_payment],
)
writer = Agent(
    name="Reporter",
    id="writer",
    model="openai:gpt-6.1-terra",
    role="Describe each calculation and label the units. Keep the scenarios separate.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[savings, loans, writer],
    max_iterations=6,
    instructions="""\
Create separate savings and loan tasks. Give each calculator the inputs for its tool.
Run the two tasks with execute_tasks_parallel.
After both finish, create and execute a reporting task containing both results.
Return the two figures and their assumptions.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "For two fictional examples, calculate the balance of $1,000 after two years "
        "at 6% annually and the monthly payment on a $1,200 one-year loan at 0% "
        "annually.",
        stream=True,
    )
