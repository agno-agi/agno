"""
Stream Reasoning to AI Elements
===============================

Ask "If five machines make five parts in five minutes, how long do 100 take?".
Prerequisites: OPENAI_API_KEY. Run this file, then start frontend/ with npm run dev.
Endpoint: http://localhost:7777/chat
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.vercel import VercelAISDK

# ---------------------------------------------------------------------------
# Create the Agent and AgentOS
# ---------------------------------------------------------------------------

assistant = Agent(
    id="vercel-reasoning-agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=SqliteDb(db_file="tmp/vercel_reasoning_agent.db"),
    add_history_to_context=True,
    markdown=True,
    reasoning_model=OpenAIResponses(id="gpt-5.6-luna", reasoning_summary="auto"),
    instructions="Solve carefully with native reasoning, then give a concise answer.",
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
