"""Reuse one HTTP client across two requests and trace each by its own ID."""

from uuid import uuid4

import httpx
from agno.agent import Agent
from agno.models.openai import OpenAIResponses


def trace_request(request: httpx.Request) -> None:
    request.headers["X-Client-Request-Id"] = str(uuid4())
    print("Sending request", request.headers["X-Client-Request-Id"])


def trace_response(response: httpx.Response) -> None:
    request_id = response.request.headers["X-Client-Request-Id"]
    print("Received", response.status_code, "for", request_id)


if __name__ == "__main__":
    with httpx.Client(
        timeout=30,
        headers={"X-Service": "library"},
        event_hooks={"request": [trace_request], "response": [trace_response]},
    ) as client:
        agent = Agent(
            model=OpenAIResponses(id="gpt-6.1-terra", http_client=client),
        )

        for topic in ("new arrivals", "staff picks"):
            run = agent.run(f"Suggest a library display heading for {topic}.")
            run.raise_for_status()
            print(run.content)
