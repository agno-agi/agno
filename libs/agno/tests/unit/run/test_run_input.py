import base64
import json
from datetime import datetime
from pathlib import Path

import pytest
from pydantic import BaseModel

from agno.db.utils import json_serializer
from agno.media import Audio, File, Image, Video
from agno.models.message import Citations, Message
from agno.run.agent import RunInput
from agno.run.team import TeamRunInput


def test_media_in_dict_input():
    """Test RunInput handles media when input_content is a list of dicts"""
    # Ensure the RunInput is created successfully
    run_input = RunInput(
        input_content=[
            {
                "role": "user",
                "content": "Hello, world!",
                "images": [Image(filepath="test.png")],
            }
        ]
    )

    # Assert the conversion to dict is successful
    run_input_dict = run_input.to_dict()
    assert run_input_dict["input_content"][0].get("images") is not None
    assert run_input_dict["input_content"][0].get("images")[0]["filepath"] == "test.png"


def test_media_in_message_input():
    """Test RunInput handles media when input_content is a list of Message objects"""
    # Ensure the RunInput is created successfully
    run_input = RunInput(
        input_content=[
            Message(role="user", content="Hello, world!", images=[Image(filepath="test.png")]),
        ]
    )

    # Assert the conversion to dict is successful
    run_input_dict = run_input.to_dict()
    assert run_input_dict["input_content"][0].get("images") is not None
    assert run_input_dict["input_content"][0].get("images")[0]["filepath"] == "test.png"


def test_media_in_dict_input_for_team():
    """Test TeamRunInput handles media when input_content is a list of dicts for Team"""
    # Ensure the TeamRunInput is created successfully
    team_run_input = TeamRunInput(
        input_content=[
            {
                "role": "user",
                "content": "Hello, world!",
                "images": [Image(filepath="test.png")],
            }
        ]
    )

    # Assert the conversion to dict is successful
    team_run_input_dict = team_run_input.to_dict()
    assert team_run_input_dict["input_content"][0].get("images") is not None
    assert team_run_input_dict["input_content"][0].get("images")[0]["filepath"] == "test.png"


def test_media_in_message_input_for_team():
    """Test TeamRunInput handles media when input_content is a list of Message objects"""
    # Ensure the TeamRunInput is created successfully
    team_run_input = TeamRunInput(
        input_content=[
            Message(role="user", content="Hello, world!", images=[Image(filepath="test.png")]),
        ]
    )

    # Assert the conversion to dict is successful
    team_run_input_dict = team_run_input.to_dict()
    assert team_run_input_dict["input_content"][0].get("images") is not None
    assert team_run_input_dict["input_content"][0].get("images")[0]["filepath"] == "test.png"


def test_mixed_dict_and_message_input_is_json_serializable():
    run_input = RunInput(
        input_content=[
            {"role": "user", "content": "Hello, world!"},
            Message(role="assistant", content="Hi!"),
        ]
    )

    run_input_dict = run_input.to_dict()
    json.dumps(run_input_dict)
    assert isinstance(run_input_dict["input_content"][1], dict)


def test_mixed_dict_and_message_input_is_json_serializable_for_team():
    team_run_input = TeamRunInput(
        input_content=[
            {"role": "user", "content": "Hello, world!"},
            Message(role="assistant", content="Hi!"),
        ]
    )

    team_run_input_dict = team_run_input.to_dict()
    json.dumps(team_run_input_dict)
    assert isinstance(team_run_input_dict["input_content"][1], dict)


def test_mixed_list_input_content_string_is_json():
    run_input = RunInput(
        input_content=[
            Message(role="user", content="Hello, world!"),
            {"role": "assistant", "content": "Hi!"},
        ]
    )

    data = json.loads(run_input.input_content_string())
    assert isinstance(data, list)
    assert isinstance(data[0], dict)
    assert isinstance(data[1], dict)


def test_mixed_list_input_content_string_is_json_for_team():
    team_run_input = TeamRunInput(
        input_content=[
            Message(role="user", content="Hello, world!"),
            {"role": "assistant", "content": "Hi!"},
        ]
    )

    data = json.loads(team_run_input.input_content_string())
    assert isinstance(data, list)
    assert isinstance(data[0], dict)
    assert isinstance(data[1], dict)


PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


class Trace(BaseModel):
    name: str


@pytest.mark.parametrize("input_cls", [RunInput, TeamRunInput])
def test_message_input_encodes_media_and_keeps_every_other_field(input_cls):
    encoded = base64.b64encode(PNG_BYTES).decode("utf-8")
    message = Message(
        role="user",
        content="Describe this \u00e9",
        images=[Image(content=PNG_BYTES), Image(filepath=Path("test.png"))],
        audio=[Audio(content=PNG_BYTES)],
        videos=[Video(content=PNG_BYTES)],
        files=[File(content=PNG_BYTES, citations=True)],
        image_output=Image(content=PNG_BYTES),
        citations=Citations(raw={"source": "doc"}),
        provider_data={"timestamp": datetime(2026, 1, 1), "trace": Trace(name="t1")},
        custom_tag="123",
    )
    run_input = input_cls(input_content=message)

    text = run_input.input_content_string()
    assert "\u00e9" in text
    for data in (json.loads(text), json.loads(json_serializer(run_input.to_dict()))["input_content"]):
        assert data["images"][0]["content"] == encoded
        assert data["images"][1]["filepath"] == "test.png"
        assert data["audio"][0]["content"] == encoded
        assert data["videos"][0]["content"] == encoded
        assert data["files"][0]["content"] == encoded
        assert data["files"][0]["citations"] is True
        assert data["image_output"]["content"] == encoded
        assert data["citations"]["raw"] == {"source": "doc"}
        assert data["provider_data"] == {"timestamp": "2026-01-01T00:00:00", "trace": {"name": "t1"}}
        assert data["custom_tag"] == "123"

    # The caller's message is left as it was
    assert message.images[0].content == PNG_BYTES


@pytest.mark.parametrize("input_cls", [RunInput, TeamRunInput])
def test_message_input_without_media_serializes_as_pydantic_does(input_cls):
    message = Message(role="user", content="hi", provider_data={"timestamp": datetime(2026, 1, 1)}, custom_tag="123")
    run_input = input_cls(input_content=message)

    assert run_input.input_content_string() == message.model_dump_json(exclude_none=True)
    assert run_input.to_dict()["input_content"] == message.model_dump(exclude_none=True)
