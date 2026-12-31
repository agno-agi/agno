"""Serve sample forecasts over standard input and output."""

from fastmcp import FastMCP

weather = FastMCP("Sample weather")


@weather.tool
def get_weather(city: str) -> str:
    """Return a sample Friday forecast for a city."""
    return f"{city} will have rain on Friday afternoon."


@weather.tool
def get_temperature(city: str) -> str:
    """Return a sample Friday temperature in degrees Celsius."""
    return f"The temperature in {city} will be 18 degrees Celsius."


if __name__ == "__main__":
    weather.run(transport="stdio", show_banner=False)
