"""
Use Backend and Frontend Tools over AG-UI
=========================================

Expose one server-side weather tool and accept a browser-side
change_background tool supplied in an AG-UI request. Frontend tools pause for
external execution; backend tools execute in Python.

Prerequisites: OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/16_agui/agent_with_tools.py
Try: POST "Check the weather in London" or supply change_background to /tools/agui
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from fastapi import FastAPI


@tool
def get_weather(location: str) -> dict:
    """Get representative weather data for a city."""
    weather = {
        "London": {
            "city": "London",
            "temperature_c": 15,
            "humidity_percent": 80,
            "conditions": "Overcast",
        },
        "Tokyo": {
            "city": "Tokyo",
            "temperature_c": 26,
            "humidity_percent": 70,
            "conditions": "Rainy",
        },
    }
    return weather.get(
        location,
        {
            "city": location,
            "temperature_c": 20,
            "humidity_percent": 60,
            "conditions": "Partly cloudy",
        },
    )


def app() -> FastAPI:
    from agno.os.interfaces.agui import AGUI

    db = SqliteDb(
        id="agui-tools-db",
        db_file="tmp/agui_tools.db",
    )

    tools_agent = Agent(
        id="agui-tools-agent",
        name="AG-UI Tools Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[get_weather],
        instructions="""\
Use get_weather for questions about the sample weather data.
If the frontend offers change_background and the user requests a change,
call it with a CSS color or gradient.
Briefly summarize the completed work.
""",
    )

    agent_os = AgentOS(
        id="agui-tools-os",
        description="AG-UI with server tools and request-scoped frontend tools.",
        agents=[tools_agent],
        interfaces=[AGUI(agent=tools_agent, prefix="/tools")],
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
