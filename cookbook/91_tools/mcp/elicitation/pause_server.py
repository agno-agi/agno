"""Ask for a departure city and a trip length in two separate MCP forms."""

from fastmcp import Context, FastMCP
from mcp_types import ElicitRequest, ElicitRequestFormParams, InputRequiredResult

mcp = FastMCP("trips")


def ask(message: str, properties: dict) -> ElicitRequest:
    schema = {"type": "object", "properties": properties, "required": list(properties)}
    return ElicitRequest(
        params=ElicitRequestFormParams(message=message, requested_schema=schema)
    )


@mcp.tool
async def plan_trip(destination: str, ctx: Context):
    """Plan a trip to a destination. Asks the user where they fly from and how long they stay."""
    state = ctx.request_state
    if not state:
        return InputRequiredResult(
            input_requests={
                "origin": ask(
                    f"Planning a trip to {destination}. Which city do you fly from?",
                    {"city": {"type": "string", "minLength": 1}},
                )
            },
            request_state="origin",
        )

    # The second form carries the city from the first answer.
    question, _, origin = state.partition("|")
    reply = ctx.input_responses[question]
    if reply.action != "accept":
        return f"Trip to {destination} not planned: the user declined to answer."
    if question == "origin":
        origin = reply.content["city"]
        return InputRequiredResult(
            input_requests={
                "stay": ask(
                    "How many nights do you stay?",
                    {"nights": {"type": "integer", "minimum": 1}},
                )
            },
            request_state=f"stay|{origin}",
        )

    nights = reply.content["nights"]
    return f"Planned {nights} nights in {destination}, flying from {origin}."


if __name__ == "__main__":
    mcp.run(transport="stdio", show_banner=False)
