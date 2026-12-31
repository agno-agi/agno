"""Read what a learning agent saved or edit one profile directly with --manual."""

import argparse
import os
from uuid import uuid4

import httpx

BASE_URL = os.getenv("AGENT_OS_BASE_URL", "http://127.0.0.1:7777")


def share_preference(client: httpx.Client, user_id: str) -> None:
    response = client.post(
        "/agents/learning-assistant/runs",
        data={
            "message": "I'm Mira Chen. Please remember that I prefer concise, numbered answers.",
            "user_id": user_id,
            "session_id": f"intro-{user_id}",
            "stream": "false",
        },
    )
    response.raise_for_status()
    run = response.json()
    if run["status"] != "COMPLETED":
        raise RuntimeError(f"Agent run ended with {run['status']}.")
    print("Agent reply:", run["content"])


def edit_profile(client: httpx.Client, user_id: str) -> None:
    profile = {"user_id": user_id, "name": "Mira Chen"}
    response = client.post(
        "/learnings",
        json={
            "learning_type": "user_profile",
            "namespace": "global",
            "user_id": user_id,
            "content": profile,
        },
    )
    response.raise_for_status()
    created = response.json()
    print("Before:", created["content"])

    # PATCH replaces the whole content object, including the profile identity.
    updated = client.patch(
        f"/learnings/{created['learning_id']}",
        json={"content": {**profile, "preferences": {"format": "numbered steps"}}},
    )
    updated.raise_for_status()


def show_learnings(client: httpx.Client, manual: bool) -> None:
    config = client.get("/config")
    config.raise_for_status()
    if config.json()["os_id"] != "learnings-os":
        raise RuntimeError("Start learnings_with_agentos.py first.")

    user_id = f"workshop-{uuid4().hex}"
    try:
        if manual:
            edit_profile(client, user_id)
        else:
            share_preference(client, user_id)
        response = client.get("/learnings", params={"user_id": user_id})
        response.raise_for_status()
        records = response.json()["data"]
        if not records:
            print("The agent did not save a learning for this user.")
        for record in records:
            print(record["learning_type"], record["content"])
    finally:
        client.delete(f"/learnings/users/{user_id}").raise_for_status()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manual",
        action="store_true",
        help="Update a profile without calling a model.",
    )
    args = parser.parse_args()
    with httpx.Client(base_url=BASE_URL, timeout=300) as client:
        show_learnings(client, args.manual)
