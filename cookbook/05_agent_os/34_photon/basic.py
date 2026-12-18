"""
Serve an Agent on Photon over the Event Stream
==============================================

Mount one Agent on AgentOS's Photon interface. The default transport connects
out to Photon's event stream when AgentOS starts, so this runs on a laptop
without a public URL or a tunnel. Each conversation is one session
(session_id = Photon space id) and each sender is one user (user_id = Photon
user id), so the agent remembers the conversation. Photos in the message reach
the agent as images; HEIC photos are converted to JPEG first.

The PhotonClient names the Photon API date this code is written against.
Photon never picks one for you.

Prerequisites: PHOTON_PROJECT_ID, PHOTON_API_KEY and OPENAI_API_KEY (see README.md)
Run: .venvs/demo/bin/python cookbook/05_agent_os/34_photon/basic.py
Try: Text your Photon line "Remember that my project is Cedar", then "What is my project?"
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.photon import Photon
from agno.tools.photon import PhotonClient

# ---------------------------------------------------------------------------
# Create the Photon AgentOS
# ---------------------------------------------------------------------------

client = PhotonClient(api_version="2026-07-01")

assistant = Agent(
    id="photon-assistant",
    name="Photon Assistant",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=SqliteDb(id="photon-basic-db", db_file="tmp/photon_basic.db"),
    instructions=[
        "You are a helpful assistant answering text messages.",
        "Keep replies short and plain: no markdown, no headings.",
    ],
    add_history_to_context=True,
    num_history_runs=5,
)

agent_os = AgentOS(
    id="photon-basic-os",
    description="AgentOS answering messages sent to a Photon line.",
    agents=[assistant],
    interfaces=[Photon(agent=assistant, client=client)],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Photon Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
