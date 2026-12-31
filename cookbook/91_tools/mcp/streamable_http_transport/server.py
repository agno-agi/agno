"""Serve a sample calendar over Streamable HTTP on loopback."""

from fastmcp import FastMCP

calendar = FastMCP("Workshop calendar")


@calendar.tool
def get_events(day: str) -> str:
    """Look up workshop events by weekday."""
    if day.casefold() == "friday":
        return "Friday at 2 PM: outdoor workshop in the courtyard."
    return f"No workshops scheduled for {day}."


@calendar.tool
def get_birthdays_this_week() -> str:
    """List birthdays on this week's calendar."""
    return "Mira's birthday is on Friday."


if __name__ == "__main__":
    calendar.run(transport="streamable-http", host="127.0.0.1", port=8000)
