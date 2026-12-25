"""Give the leader a single tool call for a two-part order question."""

from agno.agent import Agent
from agno.team import Team
from agno.tools import tool


@tool()
def lookup_product_price(product_name: str) -> str:
    """Get a static price for supported products."""
    catalog = {
        "camera": "$699 USD",
        "drone": "$899 USD",
        "laptop": "$1,249 USD",
    }
    return catalog.get(product_name.lower(), "This product is not in the catalog")


@tool()
def lookup_shipping_time(country: str) -> str:
    """Get a static shipping time by destination."""
    shipping_times = {
        "us": "3-5 business days",
        "eu": "5-7 business days",
        "asia": "7-14 business days",
    }
    return shipping_times.get(country.lower(), "Unknown shipping zone")


if __name__ == "__main__":
    planner = Agent(
        name="Order planner",
        model="openai:gpt-6.1-terra",
        role="Summarize the order using only confirmed details.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[planner],
        tools=[lookup_product_price, lookup_shipping_time],
        tool_call_limit=1,
        instructions="""\
Use your one call to check the price first.
Explain which information is still missing. Do not guess.
""",
    )
    result = team.run("How much is the camera and when will it ship to the EU?")
    result.raise_for_status()
    print("Leader calls:", [call.tool_name for call in result.tools or []])
    print(result.content)
