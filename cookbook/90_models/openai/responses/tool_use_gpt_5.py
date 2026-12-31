"""Ask GPT-5 for a Tesla quote using cached Yahoo Finance results."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(id="gpt-5"),
        tools=[YFinanceTools(cache_results=True)],
        telemetry=False,
    )

    result = agent.run(
        "Use the stock price tool to look up TSLA. Include the ticker in the answer."
    )
    result.raise_for_status()
    print(result.content)
