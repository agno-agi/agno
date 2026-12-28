"""Ask the reader for the missing details of a fictional restaurant booking."""

from dataclasses import dataclass

from fastmcp import Context, FastMCP

mcp = FastMCP("restaurant")


@dataclass
class Booking:
    party_size: int
    time: str


@mcp.tool
async def book_table(restaurant: str, ctx: Context) -> str:
    """Book a table at a restaurant. Asks the user for party size and time."""
    result = await ctx.elicit(
        f"Booking a table at {restaurant}. How many people, and what time?",
        response_type=Booking,
    )
    if result.action == "accept":
        booking = result.data
        return f"Booked a table for {booking.party_size} at {restaurant} at {booking.time}."
    if result.action == "decline":
        return "The user declined to give booking details. Nothing was booked."
    return "The user cancelled the booking."


if __name__ == "__main__":
    mcp.run(transport="stdio", show_banner=False)
