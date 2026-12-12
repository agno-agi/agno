"""
Photon Tools: Answer Inbound Messages
=====================================

Answer people who message your Photon line, from a plain asyncio program.
PhotonEventStream connects out to Photon, so this runs on a laptop without a
public URL. PhotonResponder runs the agent for each inbound message, with the
sender as user_id and the conversation as session_id. When the agent calls
send_message in that conversation, the reply goes out from the line that
received the message; otherwise the responder sends the agent's answer.

While it answers a message, PhotonTools act only on that conversation: anyone
who can text the line can write instructions into a message.

Environment variables:
    PHOTON_PROJECT_ID   Project id from the Photon dashboard (pho_prj_...)
    PHOTON_API_KEY      Project API key (pho_sk_...)
    OPENAI_API_KEY

Install: pip install -U "agno[photon]" openai (Python 3.11 or newer)
Run:     .venvs/demo/bin/python cookbook/91_tools/photon_tools_listen.py
Try:     Text your Photon line "What can you do?"
"""

import asyncio

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.photon import (
    PhotonClient,
    PhotonEventStream,
    PhotonResponder,
    PhotonTools,
)

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

# One client shared by the stream, the responder, and the tools, so they share
# one pair of HTTP clients and one cache of senders and spaces. It names the
# Photon API date this code is written against; Photon never picks one for you.
client = PhotonClient(api_version="2026-07-01")

agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[PhotonTools(client, include_tools=["send_message", "list_messages"])],
    instructions=[
        "You are a friendly assistant answering text messages. Keep replies short."
    ],
)


async def main() -> None:
    print("Listening for Photon messages. Press Ctrl+C to stop.")
    responder = PhotonResponder(agent, client)
    try:
        await PhotonEventStream(client).listen_batches(responder.handle_batch)
    finally:
        await client.aclose()


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped.")
