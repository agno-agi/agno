"""
Serve a Weather Specialist over A2A
===================================

Expose current conditions to the trip planner through the weather agent's
A2A endpoint. Look up the destination first, then request metric conditions.

Prerequisites: OPENAI_API_KEY, OPENWEATHER_API_KEY, agno[a2a,os,sqlite] and requests
Run: .venvs/demo/bin/python cookbook/05_agent_os/15_a2a/multi_agent/weather_agent.py
Try: GET http://127.0.0.1:7782/a2a/agents/weather-agent/.well-known/agent-card.json
"""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    import requests

    api_key = getenv("OPENWEATHER_API_KEY", "").strip()
    if not api_key:
        raise ValueError("Set OPENWEATHER_API_KEY before starting the weather server.")

    def get_current_weather(location: str) -> dict:
        """Look up current conditions in a city, with temperature in Celsius."""
        # OpenWeather puts the key in the query. Keep request exceptions out of tool results.
        try:
            places = requests.get(
                "https://api.openweathermap.org/geo/1.0/direct",
                params={"q": location, "limit": "1", "appid": api_key},
                timeout=10,
            )
            places.raise_for_status()
            matches = places.json()
            if not matches:
                return {"error": "No matching location."}

            place = matches[0]
            response = requests.get(
                "https://api.openweathermap.org/data/2.5/weather",
                params={
                    "lat": place["lat"],
                    "lon": place["lon"],
                    "units": "metric",
                    "appid": api_key,
                },
                timeout=10,
            )
            response.raise_for_status()
            weather = response.json()
            return {
                "location": place["name"],
                "country": place["country"],
                "temperature_c": weather["main"]["temp"],
                "conditions": weather["weather"][0]["description"],
            }
        except (requests.RequestException, KeyError, IndexError, ValueError, TypeError):
            return {"error": "Current weather is unavailable."}

    weather_agent = Agent(
        id="weather-agent",
        name="Weather Agent",
        description="An A2A specialist for current weather conditions.",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(id="a2a-weather-db", db_file="tmp/a2a_weather.db"),
        tools=[get_current_weather],
        instructions="""\
Use get_current_weather for the requested destination.
Return the location, temperature, current conditions and one practical note.
Report lookup errors clearly. Do not use current weather as a future forecast.
""",
    )
    agent_os = AgentOS(
        id="a2a-weather-os",
        description="AgentOS serving the weather specialist.",
        agents=[weather_agent],
        a2a_interface=True,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7782)
