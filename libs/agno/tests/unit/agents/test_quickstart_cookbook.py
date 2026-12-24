"""Exercise quickstart behavior with local data and scripted model replies."""

import runpy
from pathlib import Path
from unittest.mock import Mock

import pytest

from agno.models.openai import OpenAIResponses
from agno.models.response import ModelResponse

QUICKSTART = Path(__file__).resolve().parents[5] / "cookbook/00_quickstart"


@pytest.fixture
def invoke(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    model = Mock(return_value=ModelResponse(role="assistant", content="Sample answer"))
    monkeypatch.setattr(OpenAIResponses, "invoke", model)
    return model


def run_example(name: str) -> None:
    runpy.run_path(str(QUICKSTART / name), run_name="__main__")


def test_guardrails_only_send_the_normal_question(invoke, capsys):
    run_example("agent_with_guardrails.py")
    invoke.assert_called_once()
    output = capsys.readouterr().out
    questions = [m.content for m in invoke.call_args.kwargs["messages"] if m.role == "user"]
    assert questions == ["Give me two questions to ask about a quarterly report."]
    assert "Research question: Sample answer" in output
    for label in ("Personal information", "Prompt injection", "Spam"):
        assert f"{label} (ERROR):" in output


def test_storage_restores_the_question_in_a_new_agent(invoke):
    run_example("agent_with_storage.py")
    assert invoke.call_count == 2
    invoke.reset_mock()

    run_example("agent_with_storage.py")
    invoke.assert_called_once()
    history = invoke.call_args.kwargs["messages"]
    assert any("revenue growth" in str(message.content) for message in history if message.role == "user")


@pytest.mark.parametrize("invalid", ["{bad", {"ticker": "bad ticker"}, {"ticker": "AAPL", "analysis_type": "unknown"}])
def test_typed_request_rejects_bad_input_before_a_model_call(invoke, invalid):
    pytest.importorskip("yfinance")
    module = runpy.run_path(str(QUICKSTART / "agent_with_typed_input_output.py"))
    with pytest.raises(ValueError):
        module["agent_with_typed_input_output"].run(invalid)
    invoke.assert_not_called()


def test_workflow_stops_when_the_first_model_fails(invoke):
    pytest.importorskip("yfinance")
    invoke.side_effect = RuntimeError("Example outage")
    with pytest.raises(RuntimeError, match="Example outage"):
        run_example("sequential_workflow.py")
    invoke.assert_called_once()
