"""One AgentOS with a GitHub source and an offline model, driven with signed deliveries."""

import hashlib
import hmac
import json
import time
from typing import Any, AsyncIterator, Dict, Iterator, List

import pytest

from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse

SECRET = "github-webhook-secret"
REPOSITORY = "agno-agi/agno"


class RecordingModel(Model):
    """An offline model that records what each call was given and answers with a canned reply."""

    def __init__(self, reply: str = "done"):
        super().__init__(id="recording-model", name="recording-model", provider="test")
        self.reply = reply
        # The text of the newest user message of each call, in call order.
        self.inputs: List[str] = []
        # Every user message each call could see, newest last: shows whether a session was continued.
        self.histories: List[List[str]] = []

    def _record(self, args: Any, kwargs: Any) -> None:
        messages = kwargs.get("messages") or (args[0] if args else [])
        seen = [str(message.content) for message in messages if getattr(message, "role", None) == "user"]
        self.histories.append(seen)
        self.inputs.append(seen[-1] if seen else "")

    def _resp(self) -> ModelResponse:
        return ModelResponse(content=self.reply, role="assistant", response_usage=MessageMetrics())

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        self._record(args, kwargs)
        return self._resp()

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        self._record(args, kwargs)
        return self._resp()

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield await self.ainvoke(*args, **kwargs)

    def parse_args(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        return {}

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return self._resp()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return self._resp()


def issue_payload(number: int = 7, association: str = "MEMBER", sender: str = "alice", **overrides: Any) -> Dict:
    payload: Dict[str, Any] = {
        "action": "opened",
        "repository": {"full_name": REPOSITORY},
        "sender": {"login": sender, "type": "User"},
        "issue": {
            "number": number,
            "title": "Export fails",
            "body": "Steps to reproduce: click Export.",
            "html_url": f"https://github.com/{REPOSITORY}/issues/{number}",
            "state": "open",
            "user": {"login": sender},
            "author_association": association,
            "labels": [],
        },
    }
    payload.update(overrides)
    return payload


def comment_payload(
    number: int = 7, association: str = "MEMBER", sender: str = "bob", body: str = "Any update?", **overrides: Any
) -> Dict:
    payload = issue_payload(number=number, sender="alice")
    payload.update(
        {
            "action": "created",
            "sender": {"login": sender, "type": "User"},
            "comment": {
                "id": 900 + number,
                "body": body,
                "html_url": f"https://github.com/{REPOSITORY}/issues/{number}#issuecomment-1",
                "user": {"login": sender},
                "author_association": association,
            },
        }
    )
    payload.update(overrides)
    return payload


def deliver(client: Any, payload: Dict, event: str = "issues", delivery: str = "d-1"):
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    headers = {
        "X-GitHub-Event": event,
        "X-GitHub-Delivery": delivery,
        "X-Hub-Signature-256": signature,
        "Content-Type": "application/json",
    }
    return client.post("/github/events", content=body, headers=headers)


def outcomes(response: Any) -> List[Dict[str, Any]]:
    """What happened for each trigger, from a delivery's answer."""
    return response.json()["result"]["triggers"]


def wait_for_runs(model: RecordingModel, count: int, timeout: float = 10.0) -> None:
    """Runs start in the background: wait until the model has been called this many times."""
    deadline = time.monotonic() + timeout
    while len(model.inputs) < count:
        if time.monotonic() > deadline:
            raise AssertionError(f"expected {count} runs, the model was called {len(model.inputs)} times")
        time.sleep(0.02)


@pytest.fixture
def model() -> RecordingModel:
    return RecordingModel()
