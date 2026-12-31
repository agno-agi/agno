"""Look up a stock price and see which tool the agent chose."""

from agno.agent import Agent
from agno.tools.yfinance import YFinanceTools

agent_with_tools = Agent(
    name="Agent with Tools",
    model="openai:gpt-6.1-terra",
    tools=[YFinanceTools(enable_stock_fundamentals=True)],
    instructions="""Use Yahoo Finance for current prices and company fundamentals.
Include the ticker and source in your answer.
If the lookup fails, say which information is missing.""",
)

if __name__ == "__main__":
    response = agent_with_tools.run("What is the latest price for NVDA?")
    response.raise_for_status()
    for call in response.tools or []:
        print("Tool used", call.tool_name)
    print(response.content)
