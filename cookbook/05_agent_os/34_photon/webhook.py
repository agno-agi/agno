"""
Serve an Agent on Photon over a Signed Webhook
==============================================

Use the webhook transport when AgentOS runs at a public HTTPS URL. The route
`POST /photon/webhook` verifies Photon's signature and the project, answers 204,
and runs the agent in the background, so a restart can lose work in progress;
use the event stream with a persistent cursor store when work must resume after
a restart.

The interface and the toolkit share one PhotonClient. When the agent calls
send_message in the conversation it is answering, the reply goes out from the
receiving line, and the interface does not send the final answer again.

Prerequisites: PHOTON_PROJECT_ID, PHOTON_API_KEY, PHOTON_WEBHOOK_SECRET and OPENAI_API_KEY (see README.md)
Setup: In the Photon dashboard, add a webhook destination https://<your-host>/photon/webhook
       for message.received on API date 2026-07-01, the date the client below uses,
       and copy its signing secret into PHOTON_WEBHOOK_SECRET.
Run: .venvs/demo/bin/python cookbook/05_agent_os/34_photon/webhook.py
Try: Text your Photon line "What are your opening hours, and do you bake rye bread?"
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.photon import Photon, WebhookTransport
from agno.tools.photon import PhotonClient, PhotonTools

# ---------------------------------------------------------------------------
# Create the Photon AgentOS
# ---------------------------------------------------------------------------

# The Photon API date this code is written against. Photon never picks one for you.
client = PhotonClient(api_version="2026-07-01")

concierge = Agent(
    id="photon-concierge",
    name="Photon Concierge",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=SqliteDb(id="photon-webhook-db", db_file="tmp/photon_webhook.db"),
    tools=[
        PhotonTools(
            client,
            include_tools=["send_message", "list_messages", "download_attachment"],
        )
    ],
    instructions=[
        "You answer text messages for a small bakery.",
        "When a question needs two separate answers, send them as two messages with send_message.",
    ],
    add_history_to_context=True,
)

agent_os = AgentOS(
    id="photon-webhook-os",
    description="AgentOS answering Photon messages delivered to a signed webhook.",
    agents=[concierge],
    interfaces=[Photon(agent=concierge, client=client, transport=WebhookTransport())],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Photon Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
