"""Observe JSON and SSE responses without replacing the ASGI body."""

import argparse
import json
import os
import re

import httpx
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI
from starlette.types import ASGIApp, Message, Receive, Scope, Send

BASE_URL = "http://127.0.0.1:7777"
AGENT_ID = "response-middleware-agent"
RUNS = f"/agents/{AGENT_ID}/runs"


class ContentCaptureMiddleware:
    """Measure a small JSON or SSE response without changing its body."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request_id = dict(scope.get("headers", [])).get(b"x-app-uuid", b"")
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or not scope["path"].endswith("/runs")
            or not re.fullmatch(rb"[a-zA-Z0-9_-]{1,64}", request_id)
        ):
            await self.app(scope, receive, send)
            return

        body = bytearray()
        limit = 64 * 1024
        streaming = False
        capture = False

        async def capture_send(message: Message) -> None:
            nonlocal streaming, capture
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                content_type = dict(headers).get(b"content-type", b"").split(b";")[0]
                streaming = content_type == b"text/event-stream"
                capture = message["status"] == 200 and (
                    streaming or content_type == b"application/json"
                )
                if capture:
                    headers.append((b"x-content-capture", b"enabled"))
                    message = {**message, "headers": headers}
            # Forward every frame, including oversized responses.
            await send(message)
            if capture and message["type"] == "http.response.body":
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > limit:
                    capture = False
                    print("Skipped capture above 64 KiB.")
                    return
                body.extend(chunk)
                if not message.get("more_body", False):
                    self.notify_from_body(request_id.decode(), bytes(body), streaming)

        await self.app(scope, receive, capture_send)

    @staticmethod
    def notify_from_body(app_uuid: str, body: bytes, streaming: bool) -> None:
        """Simulate a notification using a character count instead of private text."""
        try:
            if streaming:
                # AgentOS emits each JSON event on one data line.
                events = (
                    json.loads(line[5:])
                    for line in body.splitlines()
                    if line.startswith(b"data:")
                )
                text = "".join(
                    str(event.get("content") or "")
                    for event in events
                    if event.get("event") == "RunContent"
                )
            else:
                text = str(json.loads(body).get("content") or "")
        except (ValueError, AttributeError):
            return
        mode = "SSE" if streaming else "JSON"
        print(f"Captured {len(text)} characters for {app_uuid} ({mode}).")


def app() -> FastAPI:
    db = SqliteDb(
        id="response-middleware-db", db_file="tmp/agent_os_response_middleware.db"
    )
    agent = Agent(
        id=AGENT_ID,
        name="Response Middleware Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Answer in one short sentence.
Use plain language and a concrete example.""",
    )
    server = AgentOS(
        id="response-middleware-os", db=db, agents=[agent], telemetry=False
    )
    application = server.get_app()
    application.add_middleware(ContentCaptureMiddleware)
    return application


def run_demo() -> None:
    with httpx.Client(
        base_url=BASE_URL, timeout=120, headers={"X-APP-UUID": "cookbook-app"}
    ) as client:
        question = "How does a greenhouse work?"
        response = client.post(RUNS, data={"message": question, "stream": "false"})
        response.raise_for_status()
        print("JSON capture:", response.headers.get("X-Content-Capture", "off"))
        run = response.json()
        if run.get("status") != "COMPLETED":
            raise RuntimeError(f"JSON run ended with {run.get('status')}.")
        print(run["content"])
        with client.stream(
            "POST", RUNS, data={"message": question, "stream": "true"}
        ) as stream:
            stream.raise_for_status()
            print("SSE capture:", stream.headers.get("X-Content-Capture", "off"))
            for line in stream.iter_lines():
                if line.startswith("data:"):
                    event = json.loads(line[5:])
                    if event.get("event") == "RunContent":
                        print(event.get("content") or "", end="", flush=True)
                    if event.get("event") == "RunError":
                        raise RuntimeError("The streamed run failed.")
            print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo", action="store_true", help="Call a running server on port 7777."
    )
    if parser.parse_args().demo:
        run_demo()
    elif not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY on the server.")
    else:
        uvicorn.run(app(), host="127.0.0.1", port=7777)
