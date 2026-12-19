"""
Pause on a Link in AgentOS
==========================

Serve an agent whose MCP tool asks the user to open a link, to check how the
AgentOS UI shows the pause.

With pause_on_elicitation=True, the tool's sign-in link pauses the run with a
url_action requirement: the paused tool call carries requires_url_action and
url_requests (the message and the link). Continue it with "confirmation": true
once the page is done, or "confirmation": false to decline, as for a
confirmation. link_server.py serves its own sign-in page on 127.0.0.1:8765 and
asks again until Connect was pressed there.

Prerequisites: OPENAI_API_KEY
Run: python cookbook/91_tools/mcp/elicitation/url_mode/link_agentos.py
Try: connect http://localhost:7777 at https://os.agno.com, open Calendar Agent,
and ask "Connect my calendar."
"""

import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.tools.mcp import MCPTools

SERVER = Path(__file__).parent / "link_server.py"

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

db = SqliteDb(id="mcp-link-db", db_file="tmp/mcp_link_agentos.db")

calendar_agent = Agent(
    id="calendar-agent",
    name="Calendar Agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    tools=[
        MCPTools(
            command=f"{sys.executable} {SERVER}",
            pause_on_elicitation=True,
        )
    ],
    instructions=(
        "Connect the user's calendar with connect_calendar when asked. "
        "Do not ask the user anything in chat: the tool asks them to sign in."
    ),
    markdown=True,
)

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------

agent_os = AgentOS(
    id="mcp-link-os",
    description="An agent whose MCP tool pauses the run to ask the user to open a link.",
    agents=[calendar_agent],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
