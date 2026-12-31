"""Offline checks for the local skills used by the agent and team."""

import json
import runpy
import subprocess
import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2] / "17_skills"


def test_inspect_skills_from_another_directory(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    runpy.run_path(str(SKILLS / "00_quickstart/inspect_skills.py"), run_name="__main__")
    output = capsys.readouterr().out
    for name in ("code-review", "git-workflow", "check_style.py", "commit_message.py"):
        assert name in output
    assert not list(tmp_path.iterdir())


def test_style_checker_reads_source_without_running_it():
    checker = SKILLS / "assets/code-review/scripts/check_style.py"
    result = subprocess.run(
        [sys.executable, str(checker)],
        input='raise RuntimeError("sample code")\norderTotal = 15',
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(result.stdout)
    assert not report["passed"]
    assert [issue["line"] for issue in report["issues"]] == [2]
