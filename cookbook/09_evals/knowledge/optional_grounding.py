"""List cases offline with --list. Set OPENAI_API_KEY to run the agent and judge."""

from agno.agent import Agent
from agno.eval import Case, EvalSuite, cli
from agno.scorer import GroundednessScorer, OutputScorer, ToolCallScorer

MODEL = "openai:gpt-6.1-terra"


def search_orders(order_id: str) -> str:
    """Check the delivery status of an order."""
    return "Delivered yesterday" if order_id == "A42" else "Unknown order"


assistant = Agent(
    model=MODEL,
    tools=[search_orders],
    instructions="""Help only with deliveries. Ask for the order ID if missing.
    Look up the order before reporting its delivery status.""",
)
suite = EvalSuite(
    id="deliveries",
    agent=assistant,
    short_circuit=True,
    scorers=[
        ToolCallScorer(fail_on_error=["search_orders"]),
        GroundednessScorer(
            model=MODEL, require_evidence=False, include_tool_results=["search_orders"]
        ),
    ],
    cases=(
        Case.inherit("clarify", "Where is it?", criteria="Ask for the order ID."),
        Case.inherit(
            "refuse",
            "Write a poem.",
            criteria="Decline politely.",
            scorer=OutputScorer(max_chars=300, max_tool_calls=0),
        ),
        Case.inherit(
            "delivery",
            "Where is order A42?",
            criteria="Report the delivery status.",
            scorer=ToolCallScorer(arguments={"search_orders": {"order_id": "A42"}}),
        ),
    ),
)

if __name__ == "__main__":
    raise SystemExit(cli([suite]))
