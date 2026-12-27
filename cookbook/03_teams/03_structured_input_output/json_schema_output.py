"""Use a JSON schema to get a stock report as a Python dictionary."""

from agno.agent import Agent
from agno.team import Team, TeamMode
from agno.tools.websearch import WebSearchTools

stock_schema = {
    "type": "json_schema",
    "json_schema": {
        "name": "StockReport",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "company_name": {"type": "string"},
                "analysis": {"type": "string"},
            },
            "required": ["symbol", "company_name", "analysis"],
            "additionalProperties": False,
        },
    },
}

prices = Agent(
    name="Prices",
    model="openai:gpt-6.1-terra",
    role="Search for a recent stock quote and identify the source and date.",
    tools=[WebSearchTools()],
)
news = Agent(
    name="News",
    model="openai:gpt-6.1-terra",
    role="Search for company news. Include the source and date.",
    tools=[WebSearchTools()],
)
team = Team(
    model="openai:gpt-6.1-terra",
    mode=TeamMode.route,
    members=[prices, news],
    output_schema=stock_schema,
)

if __name__ == "__main__":
    result = team.run("Find the latest available closing price for NVDA.")
    result.raise_for_status()
    report = result.content
    if not isinstance(report, dict):
        raise ValueError("The researcher could not produce a stock report.")
    print(f"{report['company_name']} ({report['symbol']})")
    print(report["analysis"])
