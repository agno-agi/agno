"""Check the local calendar URL before asking the reader to continue."""

import os
import re

from agno.run.requirement import RunRequirement
from fastmcp.client.elicitation import ElicitResult
from mcp_types import ElicitRequestURLParams


def ask_continue(url: str) -> bool:
    """Show only this demo server's local page. Let the user open it."""
    port = int(os.getenv("LINK_SERVER_PORT", "8765"))
    if not re.fullmatch(
        rf"http://127\.0\.0\.1:{port}/connect\?token=[A-Za-z0-9_-]+", url
    ):
        print("Declined an unexpected calendar link.")
        return False

    print(f"Open {url} and press Connect.")
    while True:
        choice = input("Type 'continue' when done, or 'decline': ").strip().lower()
        if choice in ("continue", "decline"):
            return choice == "continue"


def confirm_link(message, response_type, params, context):
    """Return a decision to the server without pausing the run."""
    if not isinstance(params, ElicitRequestURLParams):
        return ElicitResult(action="decline")
    print(message)
    return ElicitResult(action="accept" if ask_continue(str(params.url)) else "decline")


def answer_link(requirement: RunRequirement) -> None:
    call = requirement.tool_execution
    if not requirement.needs_url_action or not call or not call.url_requests:
        raise RuntimeError("Expected a calendar link.")

    for link in call.url_requests:
        print(link["message"])
        if not ask_continue(link["url"]):
            requirement.reject()
            return
    # The server checks whether Connect was pressed. It can ask again.
    requirement.confirm()
