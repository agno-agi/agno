"""Unit tests for local FunASR tools, without downloading models."""

import sys
from types import ModuleType
from unittest.mock import MagicMock

import pytest

from agno.tools.funasr import FunASRTools


@pytest.fixture
def fake_funasr(monkeypatch):
    # Scope the optional dependency to each test so other tools can use a real installation.
    model = MagicMock()
    for name in ("funasr", "funasr.utils", "funasr.utils.postprocess_utils"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.setattr(sys.modules["funasr"], "AutoModel", model, raising=False)
    monkeypatch.setattr(
        sys.modules["funasr.utils.postprocess_utils"],
        "rich_transcription_postprocess",
        lambda text: text.replace("<|zh|>", ""),
        raising=False,
    )
    return model


def test_init_defaults(tmp_path):
    tools = FunASRTools(base_dir=tmp_path)
    assert tools.name == "funasr"
    assert tools.model_id == "iic/SenseVoiceSmall"
    assert tools.device == "cpu"
    assert tools.language == "auto"
    assert tools.use_itn is True
    assert "transcribe" in tools.functions
    assert "read_files" in tools.functions


def test_init_custom_params(tmp_path):
    tools = FunASRTools(
        base_dir=tmp_path,
        model="iic/speech_paraformer-large",
        device="cuda",
        language="zh",
        use_itn=False,
        enable_read_files_in_base_dir=False,
    )
    assert tools.model_id == "iic/speech_paraformer-large"
    assert tools.device == "cuda"
    assert tools.language == "zh"
    assert tools.use_itn is False
    assert "transcribe" in tools.functions
    assert "read_files" not in tools.functions


def test_model_is_lazy(tmp_path):
    """The model must not be constructed until first use."""
    tools = FunASRTools(base_dir=tmp_path)
    assert tools._model is None


def test_transcribe_returns_clean_text(tmp_path, fake_funasr):
    (tmp_path / "sample.wav").touch()
    model = fake_funasr.return_value
    model.generate.return_value = [{"text": "<|zh|>hello world"}]
    tools = FunASRTools(base_dir=tmp_path)
    assert tools.transcribe("sample.wav") == "hello world"
    model.generate.assert_called_once()
    assert model.generate.call_args.kwargs["language"] == "auto"
    assert model.generate.call_args.kwargs["use_itn"] is True


@pytest.mark.parametrize("result", [[], [{"text": ""}]])
def test_silence_returns_empty_text(tmp_path, fake_funasr, result):
    (tmp_path / "empty.wav").touch()
    fake_funasr.return_value.generate.return_value = result
    assert FunASRTools(base_dir=tmp_path).transcribe("empty.wav") == ""


def test_transcribe_file_not_found(tmp_path):
    tools = FunASRTools(base_dir=tmp_path)
    result = tools.transcribe("does_not_exist.wav")
    assert "not found" in result.lower()


def test_transcribe_path_outside_base_dir(tmp_path):
    tools = FunASRTools(base_dir=tmp_path, restrict_to_base_dir=True)
    result = tools.transcribe("../../etc/passwd")
    assert "Error" in result


def test_read_files_lists_audio(tmp_path):
    (tmp_path / "a.wav").write_bytes(b"x")
    (tmp_path / "b.mp3").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("ignore me")

    tools = FunASRTools(base_dir=tmp_path)
    listing = tools.read_files()
    assert "a.wav" in listing
    assert "b.mp3" in listing
    assert "notes.txt" not in listing


def test_read_files_empty(tmp_path):
    tools = FunASRTools(base_dir=tmp_path)
    assert tools.read_files() == "No audio files found"


def test_listing_matches_transcribable_files(tmp_path):
    (tmp_path / "clip.WEBM").write_bytes(b"audio")
    (tmp_path / "recording.wav").mkdir()
    tools = FunASRTools(base_dir=tmp_path)
    assert tools.read_files() == "clip.WEBM"
    assert "not found" in tools.transcribe("recording.wav")
    assert tools._model is None


def test_file_listing_respects_path_restriction(tmp_path):
    root = tmp_path / "inbox"
    root.mkdir()
    outside = tmp_path / "outside.wav"
    outside.touch()
    try:
        (root / "link.wav").symlink_to(outside)
    except OSError:
        pytest.skip("Symlinks are unavailable")
    tools = FunASRTools(base_dir=root)
    assert tools.read_files() == "No audio files found"
    assert "outside" in tools.transcribe("link.wav")
    assert tools._model is None


def test_read_files_can_be_disabled_in_both_modes(tmp_path):
    tools = FunASRTools(base_dir=tmp_path, enable_read_files_in_base_dir=False)
    assert set(tools.functions) == set(tools.async_functions) == {"transcribe"}


@pytest.mark.asyncio
async def test_async_tools_share_the_model(tmp_path, fake_funasr):
    (tmp_path / "meeting.wav").touch()
    fake_funasr.return_value.generate.return_value = [{"text": "hello"}]
    tools = FunASRTools(base_dir=tmp_path)
    assert set(tools.async_functions) == set(tools.functions) == {"read_files", "transcribe"}
    assert await tools.ainvoke("read_files") == "meeting.wav"
    fake_funasr.assert_not_called()
    assert await tools.ainvoke("transcribe", file_name="meeting.wav") == "hello"
    assert tools.invoke("transcribe", file_name="meeting.wav") == "hello"
    fake_funasr.assert_called_once()
    assert fake_funasr.return_value.generate.call_count == 2


def test_reject_non_audio_before_loading_model(tmp_path, fake_funasr):
    notes = tmp_path / "notes.txt"
    notes.touch()
    tools = FunASRTools(base_dir=tmp_path)
    assert "Unsupported audio" in tools.transcribe(notes.name)
    fake_funasr.assert_not_called()


def test_resolved_file_must_also_be_audio(tmp_path, fake_funasr):
    notes = tmp_path / "notes.txt"
    notes.touch()
    try:
        (tmp_path / "link.wav").symlink_to(notes)
    except OSError:
        pytest.skip("Symlinks are unavailable")
    tools = FunASRTools(base_dir=tmp_path)
    assert tools.read_files() == "No audio files found"
    assert tools.transcribe("link.wav").startswith("Error")
    fake_funasr.assert_not_called()


def test_model_error_does_not_expose_local_details(tmp_path, fake_funasr):
    path = tmp_path / "clip.wav"
    path.touch()
    fake_funasr.return_value.generate.side_effect = RuntimeError(f"Failed to load {path}")
    result = FunASRTools(base_dir=tmp_path).transcribe(path.name)
    assert "Error" in result
    assert str(path) not in result
