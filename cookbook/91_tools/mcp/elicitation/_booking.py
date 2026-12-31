"""Read the restaurant form while the MCP tool waits for an answer."""

from fastmcp.client.elicitation import ElicitResult
from mcp_types import ElicitRequestFormParams


def ask_for_booking(message, response_type, params, context):
    """Return booking details or an explicit refusal while the call is open."""
    if not isinstance(params, ElicitRequestFormParams):
        return ElicitResult(action="decline")

    print(message)
    answers = {}
    for field, spec in params.requested_schema.get("properties", {}).items():
        while True:
            value = input(f"{field} (blank to decline, 'cancel' to cancel): ").strip()
            if not value:
                return ElicitResult(action="decline")
            if value.lower() == "cancel":
                return ElicitResult(action="cancel")
            if spec.get("type") != "integer":
                answers[field] = value
                break
            if value.isdecimal() and int(value) > 0:
                answers[field] = int(value)
                break
            print("Enter a positive whole number.")
    return answers
