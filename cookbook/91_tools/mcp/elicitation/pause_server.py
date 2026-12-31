"""
Pause Server
=============================

A local MCP server whose tool asks the user two questions, one at a time.

On the 2026-07-28 protocol a tool asks by returning InputRequiredResult. The
client answers and calls the tool again; request_state carries what the tool
learned from earlier answers. plan_trip asks where the user flies from, then
how many nights they stay.
"""

from fastmcp import Context, FastMCP
from mcp_types import ElicitRequest, ElicitRequestFormParams, InputRequiredResult

mcp = FastMCP("trips")


def ask(message: str, properties: dict) -> ElicitRequest:
    schema = {"type": "object", "properties": properties, "required": list(properties)}
    return ElicitRequest(
        params=ElicitRequestFormParams(message=message, requested_schema=schema)
    )


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@mcp.tool
async def plan_trip(destination: str, ctx: Context):
    """Plan a trip to a destination. Asks the user where they fly from and how long they stay."""
    state = ctx.request_state
    if not state:
        return InputRequiredResult(
            input_requests={
                "origin": ask(
                    f"Planning a trip to {destination}. Which city do you fly from?",
                    {"city": {"type": "string"}},
                )
            },
            request_state="origin",
        )
    # The user can decline a question: the tool decides what to do without the answer
    # request_state is "origin", then "stay|<origin>": its first part names the question
    reply = ctx.input_responses[state.split("|", 1)[0]]
    if reply.action != "accept":
        return f"Trip to {destination} not planned: the user declined to answer."
    if state == "origin":
        origin = ctx.input_responses["origin"].content["city"]
        return InputRequiredResult(
            input_requests={
                "stay": ask(
                    "How many nights do you stay?", {"nights": {"type": "integer"}}
                )
            },
            request_state=f"stay|{origin}",
        )
    origin = state.split("|", 1)[1]
    nights = ctx.input_responses["stay"].content["nights"]
    return f"Planned {nights} nights in {destination}, flying from {origin}."


# ---------------------------------------------------------------------------
# Run Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # The banner goes to stderr, which the agent's terminal shares
    mcp.run(show_banner=False)
