"""
Confirm a Backend Tool from useChat
===================================

Ask "Email ops@example.com with subject Hello and body Test", then approve or reject.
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
# Create Confirmation Tool
# ---------------------------------------------------------------------------


@tool(requires_confirmation=True)
def send_email(to: str, subject: str, body: str) -> str:
    """Simulate sending an email after confirmation. No email is delivered."""
    return f"Simulated email to {to} with subject '{subject}' and body '{body}'."


# ---------------------------------------------------------------------------
# Create the Agent and AgentOS
# ---------------------------------------------------------------------------

assistant = Agent(
    id="vercel-human-in-the-loop",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=SqliteDb(db_file="tmp/vercel_human_in_the_loop.db"),
    add_history_to_context=True,
    markdown=True,
    tools=[send_email],
    instructions=[
        "For an email request, call send_email with the recipient, subject and body.",
        "Do not ask for confirmation in prose. The frontend collects it when the run pauses.",
        "Never claim the tool ran until its result is available. This tool only simulates delivery.",
    ],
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
