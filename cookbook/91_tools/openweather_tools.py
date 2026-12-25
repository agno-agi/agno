"""Read current conditions, a forecast or air pollution data for one city."""

import json
from argparse import ArgumentParser
from logging import LogRecord
from os import getenv

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--city", default="Tokyo,JP")
    parser.add_argument(
        "--view", choices=["current", "forecast", "air"], default="current"
    )
    parser.add_argument("--units", choices=["metric", "imperial"], default="metric")
    args = parser.parse_args()
    for name in ["OPENAI_API_KEY", "OPENWEATHER_API_KEY"]:
        if not getenv(name):
            parser.error(f"Set {name} before running this example.")

    from agno.tools.openweather import OpenWeatherTools
    from agno.utils.log import logger

    weather = OpenWeatherTools(units=args.units)

    def read_weather() -> dict:
        """Look up the selected report using the first matching location."""
        if args.view == "forecast":
            report = weather.get_forecast(args.city, days=1)
        elif args.view == "air":
            report = weather.get_air_pollution(args.city)
        else:
            report = weather.get_current_weather(args.city)
        data = json.loads(report)
        if "error" in data:
            raise RuntimeError("Check the city and OpenWeather API access.")
        return data

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[read_weather],
        tool_call_limit=1,
        instructions="""\
Use the weather tool once. Include the resolved location and label all units.
For a forecast, summarize the three-hour intervals. For air pollution, report the
OpenWeather air quality index and pollutant readings without giving health advice.
""",
    )

    # A failed request can include the app ID in the traceback's URL.
    def omit_weather_tracebacks(record: LogRecord) -> bool:
        return record.module != "openweather" or record.exc_info is None

    units = "" if args.view == "air" else f" Weather units: {args.units}."
    logger.addFilter(omit_weather_tracebacks)
    try:
        result = agent.run(f"Summarize the {args.view} report for {args.city}.{units}")
    finally:
        logger.removeFilter(omit_weather_tracebacks)
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped OpenWeather.")
    for call in result.tools:
        if call.tool_call_error or not call.result:
            raise RuntimeError("Check the city and OpenWeather access.")
    print(result.content)
