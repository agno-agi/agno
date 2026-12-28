"""Ask which quarter to use while the report task waits for input."""

from fastmcp.client.elicitation import ElicitResult
from mcp_types import ElicitRequestFormParams


def ask_for_quarter(message, response_type, params, context):
    """Accept a quarter or decline the request."""
    if not isinstance(params, ElicitRequestFormParams):
        return ElicitResult(action="decline")
    print(message)
    while True:
        quarter = input("Q1, Q2, Q3 or Q4 (Enter to decline): ").strip().upper()
        if not quarter:
            return ElicitResult(action="decline")
        if quarter in {"Q1", "Q2", "Q3", "Q4"}:
            return {"quarter": quarter}
        print("Choose a quarter from Q1 to Q4.")
