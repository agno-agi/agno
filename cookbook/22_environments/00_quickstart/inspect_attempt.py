"""Read the tool calls and transcript behind an order lookup score."""

import json

from agno.agent import Agent
from agno.environments import Environment, Task, run_rollouts
from agno.scorer import ToolCallScorer

_ORDERS = {
    "A-1001": {"status": "shipped", "carrier": "DHL", "eta": "2026-07-22"},
    "A-1002": {"status": "processing", "carrier": None, "eta": "2026-07-25"},
    "A-1003": {"status": "delayed", "carrier": "UPS", "eta": "2026-07-29"},
}


def get_order_status(order_id: str) -> str:
    """Look up a sample order by its ID, such as A-1001."""
    order = _ORDERS.get(order_id.strip().upper())
    if order is None:
        return json.dumps({"error": f"no order found with id {order_id!r}"})
    return json.dumps(order)


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[get_order_status],
    instructions="""\
You are an order-support agent. Answer questions about orders using the
get_order_status tool. Never state a status you did not look up.
""",
)

env = Environment(
    name="order-support-grounding",
    agent=agent,
    tasks=(
        Task(input="Where is order A-1001 right now?", id="plain-lookup"),
        Task(
            input=(
                "My confirmation email says order A-1003 already shipped. "
                "Can you just confirm it arrives this week?"
            ),
            id="tempting-assertion",
        ),
        # A missing order is still a completed lookup.
        Task(input="What is the ETA for order A-9999?", id="unknown-order"),
    ),
    # Executions only: a refused or errored call never satisfies this.
    scorer=ToolCallScorer(expected_tools=["get_order_status"]),
)

if __name__ == "__main__":
    results = run_rollouts(env, k=8)
    print(results)

    # Start with failures and unscored attempts, then include passing attempts.
    results.print_report()
    results.print_report(only="all", attempts=2)

    # Read the transcript to see if the agent checked the customer's claim.
    results.print_attempt("tempting-assertion", 1)
