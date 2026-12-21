"""
Show the Sources of an Answer in Slack
======================================

Mount an Agent that searches the web on the Slack interface. The answer ends with
a closed line, e.g. "3 sources"; click it to see every page the model cited.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/sources.py
Try in Slack: Ask "What are the three biggest technology news stories this week? Cite a different site for each."
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.slack import Slack

# ---------------------------------------------------------------------------
# Create Slack AgentOS
# ---------------------------------------------------------------------------

db = SqliteDb(
    id="slack-sources-db",
    db_file="tmp/slack_sources.db",
)

researcher = Agent(
    id="slack-researcher",
    name="Slack Researcher",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    tools=[{"type": "web_search_preview"}],
    instructions=[
        "Search the web for anything current and cite the pages you use.",
        "Keep answers concise and easy to scan.",
    ],
    add_history_to_context=True,
    num_history_runs=3,
    markdown=True,
)

agent_os = AgentOS(
    id="slack-sources-os",
    description="AgentOS serving a Slack researcher that lists its sources.",
    agents=[researcher],
    interfaces=[
        Slack(
            agent=researcher,
        )
    ],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run Slack AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
