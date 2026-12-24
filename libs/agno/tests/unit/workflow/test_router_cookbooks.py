"""Run the cookbook routers using local functions and scripted editing passes."""

import runpy
from pathlib import Path
from unittest.mock import Mock

import pytest

from agno.models.openai import OpenAIResponses
from agno.models.response import ModelResponse

ROUTERS = Path(__file__).resolve().parents[5] / "cookbook/04_workflows/05_conditional_branching"


@pytest.fixture
def replies(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    invoke = Mock(side_effect=AssertionError("Unexpected model request"))
    monkeypatch.setattr(OpenAIResponses, "invoke", invoke)
    return invoke


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("string_selector", ["Billing needs", "Account access", "General support"]),
        ("nested_choices", ["ready for pickup", "3 business days", "1 business day."]),
        (
            "selector_types",
            ["name Cedar pencil", "price $2.00", "list Cedar pencil · $2.00", "group Cedar pencil · $2.00"],
        ),
    ],
)
def test_local_router_paths(name, expected, replies, capsys):
    runpy.run_path(str(ROUTERS / f"{name}.py"), run_name="__main__")
    output = capsys.readouterr().out
    for text in expected:
        assert text in output
    replies.assert_not_called()


def test_each_editor_receives_the_previous_revision(replies):
    workflow = runpy.run_path(str(ROUTERS / "loop_in_choices.py"))["workflow"]
    fast = workflow.run("Quick reply")
    fast.raise_for_status()
    assert "Saturday" in fast.content
    replies.assert_not_called()

    replies.side_effect = [ModelResponse(role="assistant", content=text) for text in ("Draft 22", "Edit 33", "Edit 44")]
    final = workflow.run("Polish a library notice")
    final.raise_for_status()
    assert final.content == "Edit 44"
    assert replies.call_count == 3
    for call, previous in zip(replies.call_args_list[1:], ("Draft 22", "Edit 33")):
        assert any(previous in str(m.content) for m in call.kwargs["messages"] if m.role == "user")
