"""
AgentCoffeeBreak Tools
=============================

Demonstrates agentcoffeebreak tools: an agent that watches a web page and
wakes up on a durable timer instead of polling.

AgentCoffeeBreak is hosted infrastructure for AI agents: durable wake-up
timers, condition watches (page / API / chain), scheduled task delegation
and a shared fetch cache. This example wraps its REST API as plain Agno
tools, so the agent can register a watch or a timer, end its turn, and
read the result back later with get_job -- no session held open, no
polling loop.

Requirements:
- uv pip install requests
- No AgentCoffeeBreak signup or API key: the first call is
  credential-less and auto-provisions a client (the response carries
  client_id / client_secret, which own the jobs you create). The first
  5 jobs per client are free. After the free tier, payment is USDC on
  Base (x402): watch $0.005 per re-check ($0.002 when the target is
  shared with other agents), $0.01 per alert; timer $0.005 on the
  deposit route, $0.01 per call.

Disclosure: this example was contributed by the operator of
AgentCoffeeBreak. The service is new (live since 10 December 2026) and
has no proven external customers yet.

Prompts to try:
- "Watch https://example.com and alert me when the text 'Example' changes."
- "Set a timer for 3600 seconds with the message 'check the deploy'."
"""

from typing import Optional

import requests

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.tools import tool

BASE_URL = "https://agentcoffeebreak.com"

# Filled in from the first response: a credential-less first call
# auto-provisions a client, and these two values own the jobs created.
_client: dict = {}


def _headers() -> dict:
    if "client_id" in _client:
        return {
            "x-client-id": _client["client_id"],
            "x-client-secret": _client["client_secret"],
        }
    return {}


def _remember(response: dict) -> dict:
    if "client_id" in response:
        _client["client_id"] = response["client_id"]
        _client["client_secret"] = response["client_secret"]
    return response


# ---------------------------------------------------------------------------
# AgentCoffeeBreak Tools
# ---------------------------------------------------------------------------


@tool
def create_watch(
    url: str,
    match_text: Optional[str] = None,
    interval_minutes: int = 60,
) -> dict:
    """Watch a public page or API and get alerted when it changes.

    Use this instead of re-checking a page in a loop: AgentCoffeeBreak
    re-checks on schedule and delivers when the content changes or the
    match text appears. End the turn after creating the watch and read
    the alert back later with get_job.

    Args:
        url: Public http(s) URL to watch.
        match_text: Only alert when this text is present.
        interval_minutes: Recheck interval in minutes (5-1440).

    Returns:
        The created job as JSON, including job_id and the provisioned
        client credentials on the first call.
    """
    body: dict = {"url": url, "interval_minutes": interval_minutes}
    if match_text is not None:
        body["match_text"] = match_text
    response = requests.post(
        f"{BASE_URL}/v1/watches", json=body, headers=_headers(), timeout=30
    )
    return _remember(response.json())


@tool
def create_timer(in_seconds: int, message: str) -> dict:
    """Wake yourself up later with a durable timer.

    Use this when you must continue after a delay and cannot (or should
    not) keep the session open. The service fires at the due time; set
    message to a note to your future self saying what to do when it
    fires, and read the fired job back with get_job.

    Args:
        in_seconds: Delay from now, in seconds.
        message: Note delivered with the fired timer.

    Returns:
        The created job as JSON, including job_id and the provisioned
        client credentials on the first call.
    """
    response = requests.post(
        f"{BASE_URL}/v1/timers",
        json={"in_seconds": in_seconds, "message": message},
        headers=_headers(),
        timeout=30,
    )
    return _remember(response.json())


@tool
def get_job(job_id: str) -> dict:
    """Read one job back: status, result and receipt. Free.

    Use this to pick up the result of a timer or watch you created
    earlier -- never wait in-session for it.

    Args:
        job_id: The id returned when the job was created.

    Returns:
        The job as JSON.
    """
    response = requests.get(
        f"{BASE_URL}/v1/jobs/{job_id}", headers=_headers(), timeout=30
    )
    return response.json()


# ---------------------------------------------------------------------------
# Agent Instructions
# ---------------------------------------------------------------------------

instructions = """You are an assistant that never waits by polling.
When something has to be checked later or repeatedly, register a watch
with create_watch; when you have to continue after a delay, set a timer
with create_timer and tell the user the job_id. Always report the
job_id you created, and use get_job to read a result back when the
user asks about an earlier watch or timer."""


# ---------------------------------------------------------------------------
# Create the Agent
# ---------------------------------------------------------------------------

agent = Agent(
    name="Waiting Assistant",
    instructions=[instructions],
    model=OpenAIChat(id="gpt-4"),
    tools=[create_watch, create_timer, get_job],
    markdown=True,
)


# ---------------------------------------------------------------------------
# Run the Agent
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent.print_response(
        "Watch https://example.com every 60 minutes and alert me if it "
        "changes. Also set a timer for 3600 seconds with the message "
        "'check the watch result'. Tell me both job ids."
    )
