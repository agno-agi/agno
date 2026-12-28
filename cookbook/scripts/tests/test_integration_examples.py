"""Check integration examples without hosted providers."""

import runpy
import sys
from pathlib import Path

import pytest

INTEGRATIONS = Path(__file__).resolve().parents[2] / "92_integrations"


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("standalone_memory_surreal.py", ["Enjoys tennis", "After: ['Jane Mary Doe']"]),
        (
            "memory_search_surreal.py",
            [
                "first_n ['The user hikes on weekends.']",
                "last_n ['The user reads science fiction at night.']",
            ],
        ),
    ],
)
def test_embedded_memories(script, expected, monkeypatch, capsys, tmp_path):
    pytest.importorskip("surrealdb")
    path = INTEGRATIONS / "surrealdb" / script
    monkeypatch.syspath_prepend(str(path.parent))
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", [str(path)])
    runpy.run_path(str(path), run_name="__main__")
    output = capsys.readouterr().out
    for line in expected:
        assert line in output
