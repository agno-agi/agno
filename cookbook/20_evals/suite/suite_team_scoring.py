"""Score a team’s answers on a numeric scale and check calculator use."""

import sys

from agno.agent import Agent
from agno.eval import Case, JudgeMode, cli
from agno.team import Team
from agno.tools.calculator import CalculatorTools

calculator = Agent(
    id="calculator",
    model="openai:gpt-6.1-terra",
    tools=[CalculatorTools()],
    instructions="Use the calculator tools for every arithmetic operation. Never compute arithmetic yourself.",
)
writer = Agent(
    id="writer",
    model="openai:gpt-6.1-terra",
    instructions="Answer in one clear paragraph.",
)
assistant_team = Team(
    id="assistant-team",
    model="openai:gpt-6.1-terra",
    members=[calculator, writer],
    instructions="Delegate arithmetic to the calculator member and writing to the writer member, then report the member's result.",
)

CASES = (
    Case(
        name="team_uses_calculator",
        team=assistant_team,
        input="What is 4891 multiplied by 7238?",
        tags=("smoke",),
        judge_model="openai:gpt-6.1-terra",
        criteria="States that the product is 35,401,058.",
        judge_mode=JudgeMode.NUMERIC,
        judge_threshold=7,
        expected_tool_calls=("multiply",),
    ),
    Case(
        name="team_explains_clearly",
        team=assistant_team,
        input="Explain compound interest in one paragraph.",
        judge_model="openai:gpt-6.1-terra",
        criteria="Explains that interest is earned on both the principal and previously earned interest.",
        judge_mode=JudgeMode.NUMERIC,
        judge_threshold=7,
    ),
)

if __name__ == "__main__":
    sys.exit(cli(CASES))
