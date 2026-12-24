"""Upload a workshop note, find it by meaning and remove the sample."""

import os
import time
from uuid import uuid4

import httpx

BASE_URL = os.getenv("AGENT_OS_BASE_URL", "http://127.0.0.1:7777")


def wait_for_note(client: httpx.Client, content_id: str) -> None:
    for _ in range(60):
        response = client.get(f"/knowledge/content/{content_id}/status")
        response.raise_for_status()
        report = response.json()
        if report["status"] == "completed":
            return
        if report["status"] == "partial":
            print("Only part of the note was indexed.", report.get("status_message"))
            return
        if report["status"] == "failed":
            raise RuntimeError(report.get("status_message") or "Indexing failed.")
        time.sleep(0.5)
    raise TimeoutError("The workshop note is still processing.")


def find_workshop(client: httpx.Client) -> None:
    config = client.get("/config")
    config.raise_for_status()
    if config.json()["os_id"] != "knowledge-os":
        raise RuntimeError("Start 10_knowledge/basic.py first.")

    workshop = f"Watercolor {uuid4().hex[:8]}"
    upload = client.post(
        "/knowledge/content",
        data={
            "name": workshop,
            "text_content": f"The {workshop} class meets at 10 am in the Cedar room.",
        },
    )
    upload.raise_for_status()
    content_id = upload.json()["id"]
    print("Uploaded", content_id)
    try:
        wait_for_note(client, content_id)
        question = f"Where and when should I go for {workshop}?"
        print(question)
        response = client.post(
            "/knowledge/search", json={"query": question, "max_results": 5}
        )
        response.raise_for_status()
        for result in response.json()["data"]:
            if workshop in result["content"]:
                print(result["content"])
                break
        else:
            print("The workshop note was outside the top five results.")
    finally:
        client.delete(f"/knowledge/content/{content_id}").raise_for_status()


if __name__ == "__main__":
    with httpx.Client(base_url=BASE_URL, timeout=120) as client:
        find_workshop(client)
