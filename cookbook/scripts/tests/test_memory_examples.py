"""Run the local Memory lessons without services or a model."""

import runpy
import sys
from contextlib import closing
from pathlib import Path

import pytest

MEMORY = Path(__file__).resolve().parents[2] / "14_memory"


def test_profile_edit_keeps_only_the_corrected_name(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "openai", None)
    example = runpy.run_path(
        str(MEMORY / "00_quickstart/edit_profile.py"), run_name="__main__"
    )

    assert "Before Jane enjoys tennis." in capsys.readouterr().out
    saved = example["manager"].get_user_memories(user_id="jane")
    assert [item.memory for item in saved] == ["The user's name is Jane Mary Doe."]


def test_chronological_search_needs_no_openai(monkeypatch, capsys):
    path = MEMORY / "03_memory_manager/search_memories.py"
    monkeypatch.setattr(sys, "argv", [str(path)])
    monkeypatch.setitem(sys.modules, "openai", None)
    result = runpy.run_path(str(path), run_name="__main__")

    assert result["manager"].model is None
    output = capsys.readouterr().out
    assert "first_n ['The user hikes on weekends.']" in output
    assert "last_n ['The user reads science fiction at night.']" in output


def test_reopen_profile_keeps_users_separate(monkeypatch, tmp_path):
    from agno.memory import MemoryManager

    path = MEMORY / "00_quickstart/reopen_profile.py"
    monkeypatch.setattr(sys, "argv", [str(path)])
    monkeypatch.chdir(tmp_path)
    first = runpy.run_path(str(path), run_name="__main__")
    second = runpy.run_path(str(path), run_name="__main__")

    assert first["user_id"] != second["user_id"]
    assert first["saved"].memory == "The user plays basketball on weekends."
    with closing(first["open_database"]("sqlite")) as db:
        manager = MemoryManager(db=db)
        assert manager.get_user_memory(first["memory_id"], first["user_id"])
        assert manager.get_user_memory(first["memory_id"], second["user_id"]) is None


@pytest.mark.parametrize("backend", ["postgres", "mongodb", "redis"])
def test_reopen_profile_requires_explicit_service_url(monkeypatch, backend):
    path = MEMORY / "00_quickstart/reopen_profile.py"
    variable = f"MEMORY_{backend.upper()}_URL"
    monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(sys, "argv", [str(path), "--backend", backend])
    with pytest.raises(SystemExit, match=variable):
        runpy.run_path(str(path), run_name="__main__")
