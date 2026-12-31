"""List cases offline with --list. Set OPENAI_API_KEY to run the agent and judge."""

from agno.agent import Agent
from agno.eval import Case, EvalSuite, cli
from agno.models.openai import OpenAIResponses
from agno.scorer import GroundednessScorer, OutputScorer, ToolCallScorer
from agno.tools import ToolResult, tool
from pydantic import BaseModel


class Delivery(BaseModel):
    status: str


@tool(output_schema=Delivery)
def search_orders(order_id: str) -> ToolResult:
    """Check the delivery status of an order."""
    delivery = Delivery(
        status="Delivered yesterday" if order_id == "A42" else "Unknown order"
    )
    return ToolResult(content=delivery.status, structured_content=delivery)


assistant = Agent(
    model=OpenAIResponses(id="gpt-6.1-terra"),
    tools=[search_orders],
    instructions="""Help only with deliveries. Ask for the order ID if missing.
    Look up the order before reporting its delivery status.""",
)
suite = EvalSuite(
    id="deliveries",
    agent=assistant,
    short_circuit=True,
    scorers=[
        ToolCallScorer(
            fail_on_error=["search_orders"], validate_results=["search_orders"]
        ),
        GroundednessScorer(
            model=OpenAIResponses(id="gpt-6.1-terra"),
            require_evidence=False,
            include_tool_results=["search_orders"],
        ),
    ],
    cases=(
        Case("clarify", "Where is it?", criteria="Ask for the order ID."),
        Case(
            "refuse",
            "Write a poem.",
            criteria="Decline politely.",
            scorers=[OutputScorer(max_chars=300, max_tool_calls=0)],
        ),
        Case(
            "delivery",
            "Where is order A42?",
            criteria="Report the delivery status.",
            scorers=[
                ToolCallScorer(
                    name="order-id", arguments={"search_orders": {"order_id": "A42"}}
                )
            ],
        ),
    ),
)

if __name__ == "__main__":
    raise SystemExit(cli([suite]))
