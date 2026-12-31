"""Run a decorated function and a toolkit directly, with no model or API key."""

import asyncio

from agno.tools import Toolkit, tool


@tool
def get_weather(city: str) -> str:
    """Return a sample forecast for a city."""
    return f"Sunny in {city}"


def get_temperature(city: str) -> dict:
    """Return the temperature in degrees Celsius."""
    return {"city": city, "celsius": 18}


async def aget_temperature(city: str) -> dict:
    """In an application, await the weather provider's async client here."""
    return get_temperature(city)


weather = Toolkit(
    tools=[get_temperature],
    async_tools=[(aget_temperature, "get_temperature")],
)


async def main():
    print(get_weather.invoke(city="London"))
    print(await get_weather.ainvoke(city="London"))
    print(weather.invoke(city="London"))
    print(await weather.ainvoke(city="London"))


if __name__ == "__main__":
    asyncio.run(main())
