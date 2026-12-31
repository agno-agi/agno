"""An Agent or Team run whose input is a Message carrying image bytes completes and is stored."""

from datetime import datetime
from typing import Union
from unittest.mock import AsyncMock, MagicMock

import pytest
from openai.types.chat import ChatCompletion

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.media import Image
from agno.models.message import Citations, Message
from agno.models.openai import OpenAIChat
from agno.run.base import RunStatus
from agno.team import Team

PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


def _completion() -> ChatCompletion:
    return ChatCompletion.model_validate(
        {
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 0,
            "model": "gpt-test",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": "A tiny image."},
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }
    )


def _model() -> OpenAIChat:
    model = OpenAIChat(id="gpt-test", api_key="test")
    model.client = MagicMock()
    model.client.is_closed.return_value = False
    model.client.chat.completions.create.return_value = _completion()
    model.async_client = MagicMock()
    model.async_client.is_closed.return_value = False
    model.async_client.chat.completions.create = AsyncMock(return_value=_completion())
    return model


def _build(kind: str, tmp_path) -> Union[Agent, Team]:
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    if kind == "agent":
        return Agent(id="entity", model=_model(), db=db, telemetry=False)
    return Team(id="entity", members=[], model=_model(), db=db, telemetry=False)


def _message() -> Message:
    return Message(
        role="user",
        content="Describe this",
        images=[Image(content=PNG_BYTES, format="png")],
        citations=Citations(raw={"source": "doc"}),
        provider_data={"timestamp": datetime(2026, 1, 1)},
        custom_tag="123",
    )


def _assert_completed_and_stored(kind: str, tmp_path, response) -> None:
    assert response.status == RunStatus.completed
    assert response.content == "A tiny image."

    # A new entity and db handle, so the input comes from the file and not from a cached session
    session = _build(kind, tmp_path).get_session(session_id="s1")
    stored = next(run for run in session.runs if run.run_id == response.run_id).input.input_content
    assert stored["citations"]["raw"] == {"source": "doc"}
    assert stored["custom_tag"] == "123"
    assert stored["provider_data"] == {"timestamp": "2026-01-01T00:00:00"}
    assert Message.from_dict(stored).images[0].content == PNG_BYTES


@pytest.mark.parametrize("kind", ["agent", "team"])
def test_run_with_image_bytes_message_input(kind, tmp_path):
    response = _build(kind, tmp_path).run(input=_message(), session_id="s1")
    _assert_completed_and_stored(kind, tmp_path, response)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agent", "team"])
async def test_arun_with_image_bytes_message_input(kind, tmp_path):
    response = await _build(kind, tmp_path).arun(input=_message(), session_id="s1")
    _assert_completed_and_stored(kind, tmp_path, response)
