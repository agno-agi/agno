"""
Photon Tools
============

Message people over iMessage, SMS, WhatsApp, email and Telegram through Photon
(https://photon.codes). The agent finds the person, opens the conversation,
sends, and checks delivery. Sending asks for confirmation first, because
messages reach real people. A sent message reports "dispatched" first and
"delivered" once the receipt arrives, usually within a minute.

Environment variables:
    PHOTON_PROJECT_ID   Project id from the Photon dashboard (pho_prj_...)
    PHOTON_API_KEY      Project API key (pho_sk_...)
    PHOTON_RECIPIENT    Phone number or email the person uses on iMessage. On a
                        shared iMessage line, the person must text the line first.
    OPENAI_API_KEY

Install: pip install -U "agno[photon]" openai (Python 3.11 or newer)
Run:     .venvs/demo/bin/python cookbook/91_tools/photon_tools.py
"""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.tools.photon import PhotonClient, PhotonTools

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

# The Photon API date this code is written against. Photon never picks one for you.
client = PhotonClient(api_version="2026-07-01")

# Example 1: The default tools, with confirmation before each send.
# continue_run reads the paused run back from the database, so pass the same
# session_id to both calls.
agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[PhotonTools(client, requires_confirmation_tools=["send_message"])],
    db=SqliteDb(db_file="tmp/photon_tools.db"),
)

# Example 2: Every tool, including attachments, read receipts and typing.
agent_all = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[PhotonTools(client, all=True, requires_confirmation_tools=["send_message"])],
    db=SqliteDb(db_file="tmp/photon_tools.db"),
)

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    recipient = getenv("PHOTON_RECIPIENT", "+14155550100")
    session_id = "photon-outreach"
    run = agent.run(
        f"Text {recipient} on iMessage: 'Your order is ready for pickup.' Then check it was delivered.",
        session_id=session_id,
    )
    while run.active_requirements:
        for requirement in run.active_requirements:
            if not requirement.needs_confirmation:
                continue
            execution = requirement.tool_execution
            print(
                f"Agent wants to call {execution.tool_name} with {execution.tool_args}"
            )
            if input("Send? [y/N] ").strip().lower() == "y":
                requirement.confirm()
            else:
                requirement.reject()
        run = agent.continue_run(
            run_id=run.run_id, session_id=session_id, requirements=run.requirements
        )
    print(run.content)
