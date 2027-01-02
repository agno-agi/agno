"""
Render Backend Tools in AI Elements
===================================

Ask "What is the weather in London?". Weather values are fixed demo data.
Prerequisites: OPENAI_API_KEY. Run this file, then start frontend/ with npm run dev.
Endpoint: http://localhost:7777/chat
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.vercel import VercelAISDK
from agno.tools import tool

# ---------------------------------------------------------------------------
# Create Demo Tool
# ---------------------------------------------------------------------------


@tool
def get_weather(location: str) -> dict:
    """Return fixed sample weather, not a live forecast."""
    return {
        "location": location,
        "temperature_c": 15,
        "conditions": "Overcast",
        "source": "demo data",
    }


# ---------------------------------------------------------------------------
# Create the Agent and AgentOS
# ---------------------------------------------------------------------------

assistant = Agent(
    id="vercel-agent-with-tools",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=SqliteDb(db_file="tmp/vercel_agent_with_tools.db"),
    add_history_to_context=True,
    markdown=True,
    tools=[get_weather],
    instructions="Use get_weather for weather questions and identify the values as demo data.",
)

agent_os = AgentOS(
    agents=[assistant],
    interfaces=[VercelAISDK(agent=assistant)],
    cors_allowed_origins=["http://localhost:3000"],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
