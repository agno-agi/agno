"""Ask two analysts to interpret the same company data from different angles."""

from agno.agent import Agent, RunOutput
from agno.team import Team
from agno.tools.yfinance import YFinanceTools

bull_agent = Agent(
    name="Bull Analyst",
    role="Identify strengths in the company's fundamentals.",
    model="openai:gpt-6.1-terra",
    tools=[YFinanceTools(enable_stock_fundamentals=True)],
    instructions="""Look up the company's fundamentals on Yahoo Finance.
Describe one strength and the number that supports it. Flag missing data.""",
)

bear_agent = Agent(
    name="Bear Analyst",
    role="Identify risks and unanswered questions.",
    model="openai:gpt-6.1-terra",
    tools=[YFinanceTools(enable_stock_fundamentals=True)],
    instructions="""Look up the company's fundamentals on Yahoo Finance.
Describe one limitation in the figures and suggest what to verify next.""",
)

multi_agent_team = Team(
    name="Multi-Agent Team",
    model="openai:gpt-6.1-terra",
    members=[bull_agent, bear_agent],
    instructions="""Ask both analysts to review the same ticker independently.
Compare their evidence and identify one disagreement or open question.
Keep the report factual and avoid investment recommendations.""",
)

if __name__ == "__main__":
    result = multi_agent_team.run("Compare the bull and bear cases for NVIDIA (NVDA).")
    result.raise_for_status()
    for member in result.member_responses:
        if isinstance(member, RunOutput):
            member.raise_for_status()
            print("Heard from", member.agent_name)
    print(result.content)
