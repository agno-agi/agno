from agno.agent import Agent
from agno.models.vuto import Vuto


def get_latency_budget_ms(tier: str) -> str:
    """Return the target latency budget in milliseconds for a service tier."""
    budgets = {"edge": "50ms", "api": "250ms", "batch": "5000ms"}
    return budgets.get(tier.lower(), "500ms")


agent = Agent(
    model=Vuto(id="vuto-2"),
    tools=[get_latency_budget_ms],
    markdown=True,
)

agent.print_response("What is our target latency budget for the edge and api tiers?")
