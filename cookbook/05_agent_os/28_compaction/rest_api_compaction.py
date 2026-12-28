"""Compact a remote conversation and compare its stored messages before and after."""

import os
from typing import Any
from uuid import uuid4

import httpx

BASE_URL = os.getenv("AGENT_OS_BASE_URL", "http://127.0.0.1:7777")
AGENT_ID = "manual-compaction-agent"

# Keep the most recent turn intact and give the summarizer enough earlier material.
QUESTIONS = [
    "Explain database indexing in detail, with worked examples.",
    "Explain B-tree indexes in depth and when they are the right choice.",
    "Explain hash indexes and how they differ, in detail.",
    "Explain covering indexes and index-only scans, in detail.",
    "Explain partial and filtered indexes in detail, with examples.",
    "Explain when an index hurts more than it helps, in detail.",
]


def ask(client: httpx.Client, session_id: str, message: str) -> None:
    response = client.post(
        f"/agents/{AGENT_ID}/runs",
        data={"message": message, "session_id": session_id, "stream": "false"},
    )
    response.raise_for_status()
    run = response.json()
    if run["status"] != "COMPLETED":
        raise RuntimeError(f"Run ended with {run['status']}: {run.get('content')}")


def compact(client: httpx.Client, session_id: str) -> dict[str, Any]:
    response = client.post(f"/agents/{AGENT_ID}/sessions/{session_id}/compact")
    response.raise_for_status()
    result = response.json()
    print(result["status"], result["message"])
    record = result.get("record") or {}
    if (
        record.get("tokens_before") is not None
        and record.get("tokens_after") is not None
    ):
        print(
            "Tokens before and after", record["tokens_before"], record["tokens_after"]
        )
    return result


def stored_messages(client: httpx.Client, session_id: str) -> list:
    response = client.get(f"/sessions/{session_id}", params={"type": "agent"})
    response.raise_for_status()
    return response.json()["chat_history"]


def main() -> None:
    session_id = f"compaction-rest-{uuid4().hex[:8]}"
    with httpx.Client(base_url=BASE_URL, timeout=300.0) as client:
        print("Session", session_id)
        # Only a missing session before the first turn is expected.
        try:
            compact(client, session_id)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
            print("No session before the first turn (404)")

        for question in QUESTIONS:
            print(question)
            ask(client, session_id, question)

        before = stored_messages(client, session_id)
        result = compact(client, session_id)
        if not result["compacted"]:
            return

        after = stored_messages(client, session_id)
        print("Stored messages before and after", len(before), len(after))
        if before != after:
            raise RuntimeError("The stored conversation changed during compaction.")

        # With no new turns there is nothing else to summarize.
        compact(client, session_id)


if __name__ == "__main__":
    main()
