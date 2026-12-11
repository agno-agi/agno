"""
Show Agent Reasoning on Microsoft Teams
========================================

Show the agent's reasoning steps before the final reply. ReasoningTools lets the
agent think out loud with its think and analyze tools; MSTeams(show_reasoning=True)
sends those steps in italics ahead of the answer. A simple follow-up the agent can
answer directly may skip them.
Prerequisites: OPENAI_API_KEY and the MICROSOFT_APP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/reasoning_agent.py
Try: Ask for a comparison of two approaches to reducing API latency.
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.msteams import MSTeams
from agno.tools.reasoning import ReasoningTools

# ---------------------------------------------------------------------------
# Create the Teams AgentOS
# ---------------------------------------------------------------------------

reasoning_agent = Agent(
    id="msteams-reasoning-agent",
    name="Teams Reasoning Agent",
    model=OpenAIResponses(id="gpt-5.5"),
    tools=[ReasoningTools(add_instructions=True)],
    db=SqliteDb(id="msteams-reasoning-db", db_file="tmp/msteams_reasoning.db"),
    add_history_to_context=True,
    instructions="Compare the alternatives carefully. Keep reasoning focused and the final answer concise.",
)
agent_os = AgentOS(
    id="msteams-reasoning-os",
    agents=[reasoning_agent],
    interfaces=[MSTeams(agent=reasoning_agent, show_reasoning=True)],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Teams Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
