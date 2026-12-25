"""Compare dated stock data with Yahoo Finance and an Azure o3 deployment."""

from os import getenv

from agno.agent import Agent
from agno.models.azure.openai_chat import AzureOpenAI

if __name__ == "__main__":
    deployment = getenv("AZURE_OPENAI_DEPLOYMENT")
    if not deployment:
        raise SystemExit("Set AZURE_OPENAI_DEPLOYMENT to your o3 deployment name.")

    from agno.tools.yfinance import YFinanceTools

    agent = Agent(
        model=AzureOpenAI(id="o3", azure_deployment=deployment),
        tools=[
            YFinanceTools(
                enable_analyst_recommendations=True,
                enable_company_info=True,
                enable_company_news=True,
            )
        ],
        instructions="""\
Compare prices and recent company news in a table.
Include the sources and dates. Mark missing values and avoid trading advice.
""",
    )
    agent.print_response("Compare NVDA and TSLA using Yahoo Finance.", stream=False)
