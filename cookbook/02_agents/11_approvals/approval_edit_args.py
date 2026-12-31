"""
Approval Edit Args
=============================

Approve a tool call with edited arguments: the approver changes the draft and the tool runs with the edit.
"""

import os
import time

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.tools import tool

DB_FILE = "tmp/approvals_edit_args.db"

sent_emails = []


@approval
@tool(requires_confirmation=True)
def send_email(to: str, subject: str, body: str) -> str:
    """Send an email.

    Args:
        to (str): Recipient address.
        subject (str): Subject line.
        body (str): Text of the email.

    Returns:
        str: Delivery confirmation.
    """
    sent_emails.append({"to": to, "subject": subject, "body": body})
    return f"Email sent to {to} with subject '{subject}' and body: {body}"


# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------
os.makedirs("tmp", exist_ok=True)
if os.path.exists(DB_FILE):
    os.remove(DB_FILE)

db = SqliteDb(
    db_file=DB_FILE, session_table="agent_sessions", approvals_table="approvals"
)
agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[send_email],
    db=db,
    markdown=True,
)

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # Step 1: Run - the agent drafts the email and pauses for approval
    print("--- Step 1: Running agent (expects pause) ---")
    run_response = agent.run(
        "Email dana@example.com that the launch moved to Friday. Keep it to one sentence."
    )
    assert run_response.is_paused, f"Expected paused, got {run_response.status}"

    # Step 2: Read the draft from the approval record
    print("\n--- Step 2: Reading the draft from the approval record ---")
    approvals_list, total = db.get_approvals(status="pending")
    assert total == 1, f"Expected 1 pending approval, got {total}"
    approval_record = approvals_list[0]
    draft = approval_record["requirements"][0]["tool_execution"]
    tool_call_id = draft["tool_call_id"]
    print(f"  Tool:    {draft['tool_name']}")
    print(f"  To:      {draft['tool_args']['to']}")
    print(f"  Subject: {draft['tool_args']['subject']}")
    print(f"  Body:    {draft['tool_args']['body']}")

    # Step 3: Approve with an edited body. Edits are keyed by tool call id, and
    # only arguments the call already has can be changed.
    print("\n--- Step 3: Approving with an edited body ---")
    edited_body = (
        "Hi Dana, the launch has moved to Friday at 10am. Details to follow. - Sam"
    )
    resolved = db.update_approval(
        approval_record["id"],
        expected_status="pending",
        status="approved",
        resolved_by="sam@example.com",
        resolved_at=int(time.time()),
        resolution_data={"tool_args": {tool_call_id: {"body": edited_body}}},
    )
    assert resolved is not None and resolved["status"] == "approved"

    # Step 4: Continue the run - the tool runs with the edited body
    print("\n--- Step 4: Continuing the run ---")
    run_response = agent.continue_run(
        run_id=run_response.run_id, session_id=run_response.session_id
    )
    assert not run_response.is_paused, "Expected run to complete, but it's still paused"
    assert len(sent_emails) == 1, f"Expected 1 email, got {len(sent_emails)}"
    assert sent_emails[0]["body"] == edited_body
    assert sent_emails[0]["to"] == draft["tool_args"]["to"]
    print(f"  Sent body: {sent_emails[0]['body']}")
    print(f"  Agent reply: {run_response.content}")

    # Step 5: The record keeps the draft beside the edit and who made it
    print("\n--- Step 5: Checking the approval record ---")
    record = db.get_approval(approval_record["id"])
    original = record["requirements"][0]["tool_execution"]["tool_args"]["body"]
    edit = record["resolution_data"]["tool_args"][tool_call_id]["body"]
    assert original == draft["tool_args"]["body"]
    assert edit == edited_body
    print(f"  Drafted by the agent: {original}")
    print(f"  Sent after the edit:  {edit}")
    print(f"  Edited by:            {record['resolved_by']}")

    print("\n--- All checks passed! ---")
