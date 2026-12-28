"""Check the restore example's output and cleanup without starting a kernel."""

import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "18_code_mode/03_persistence/restore_variables.py"
)
NOTICE = "<code_mode_restored>\nRestored 2 variables: notes, readings.\n</code_mode_restored>"


@pytest.fixture
def run_restore(monkeypatch):
    agent = MagicMock()
    code = MagicMock()
    for module, name, factory in (
        ("agno.agent", "Agent", agent),
        ("agno.db.sqlite", "SqliteDb", MagicMock()),
        ("agno.fs", "FileSystem", MagicMock()),
        ("agno.tools.code", "CodeMode", code),
    ):
        monkeypatch.setitem(sys.modules, module, SimpleNamespace(**{name: factory}))

    def run(messages):
        agent.return_value.run.return_value = SimpleNamespace(
            content="First pass", messages=messages
        )
        try:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        finally:
            session = agent.return_value.print_response.call_args.kwargs["session_id"]
            assert agent.return_value.run.call_args.kwargs["session_id"] == session
            assert code.return_value.shutdown.call_args_list == [call(session), call()]

    return run


def test_prints_current_restore_notice_before_answer(run_restore, capsys):
    run_restore(
        [SimpleNamespace(role="tool", from_history=False, content=NOTICE + "\n31")]
    )
    assert capsys.readouterr().out == f"{NOTICE}\nFirst pass\n"


@pytest.mark.parametrize(
    "messages",
    [
        None,
        [SimpleNamespace(role="assistant", content=NOTICE)],
        [SimpleNamespace(role="tool", from_history=True, content=NOTICE)],
        [
            SimpleNamespace(
                role="tool", from_history=False, content="<code_mode_restored>"
            )
        ],
    ],
)
def test_rejects_unverified_restore(run_restore, capsys, messages):
    with pytest.raises(SystemExit, match="No restore notice"):
        run_restore(messages)
    assert "First pass" not in capsys.readouterr().out
