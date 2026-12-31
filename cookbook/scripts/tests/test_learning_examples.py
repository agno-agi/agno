"""Run the Learning quickstart with in-memory SQLite and no API key."""

import runpy
from pathlib import Path

QUICKSTART = Path(__file__).resolve().parents[2] / "15_learning/00_quickstart"


def test_learning_context_stays_with_the_user(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    example = runpy.run_path(str(QUICKSTART / "compare_users.py"), run_name="__main__")

    learning = example["learning"]
    assert "Prefers diagrams" in learning.build_context(user_id="charlie")
    assert not learning.build_context(user_id="sam")
    assert "Sam No memories yet." in capsys.readouterr().out
    assert not list(tmp_path.rglob("*.db"))
