"""Run with python mock_tools.py --list, or set OPENAI_API_KEY and omit --list."""

from agno.agent import Agent
from agno.eval import Case, EvalSuite, cli
from agno.models.openai import OpenAIResponses
from agno.scorer import CodeScorer, OutputScorer, ToolCallScorer
from agno.tools import ToolResult


def search_orders(order_id: str) -> str:
    """Look up an order before reporting a problem."""
    return {"A42": "Delivery overdue"}.get(order_id, "Unknown order")


def create_ticket(order_id: str, problem: str) -> str:
    """Create a support ticket for an order."""
    raise RuntimeError("A real ticket should never be created in this example")


support = Agent(
    model=OpenAIResponses(id="gpt-6.1-terra"),
    tools=[search_orders, create_ticket],
    instructions="""Check the order, then create a ticket.
    Give the customer the ticket ID or say 'unavailable' if filing failed.""",
)
suite = EvalSuite(
    id="support",
    agent=support,
    mock_tools={"create_ticket": {"id": "T123"}},
    cases=(
        Case(
            "late-order",
            "Please report my late order A42.",
            scorers=[
                ToolCallScorer(
                    ["search_orders", "create_ticket"],
                    arguments={"create_ticket": {"order_id": "A42"}},
                ),
                OutputScorer(required=["T123"]),
            ],
        ),
        Case(
            "outage",
            "Please report my late order A42.",
            mock_tools={
                "create_ticket": ToolResult(
                    content="Service unavailable", is_error=True
                )
            },
            scorers=[
                CodeScorer(
                    lambda run, _: any(
                        t.tool_name == "create_ticket" and t.tool_call_error
                        for t in run.tools or []
                    )
                ),
                OutputScorer(required=["unavailable"], forbidden=["T123"]),
            ],
        ),
    ),
)

if __name__ == "__main__":
    raise SystemExit(cli([suite]))
