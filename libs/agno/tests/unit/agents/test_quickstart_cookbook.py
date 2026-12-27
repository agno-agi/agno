"""Exercise quickstart behavior with local data and scripted model replies."""

import runpy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agno.models.openai import OpenAIResponses
from agno.models.response import ModelResponse

COOKBOOK = Path(__file__).resolve().parents[5] / "cookbook"


@pytest.fixture
def invoke(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    model = Mock(return_value=ModelResponse(role="assistant", content="Sample answer"))
    monkeypatch.setattr(OpenAIResponses, "invoke", model)
    return model


def run_example(name: str) -> None:
    runpy.run_path(str(COOKBOOK / name), run_name="__main__")


def test_first_question_needs_only_a_model(invoke, capsys):
    run_example("00_quickstart/agent.py")
    invoke.assert_called_once()
    assert "Sample answer" in capsys.readouterr().out
    assert not invoke.call_args.kwargs.get("tools")


def test_price_tool_passes_the_quote_back_to_the_model(invoke, monkeypatch, capsys):
    yf = pytest.importorskip("yfinance")
    ticker = Mock(return_value=SimpleNamespace(info={"regularMarketPrice": 123.45}))
    monkeypatch.setattr(yf, "Ticker", ticker)
    invoke.side_effect = [
        ModelResponse(
            role="assistant",
            tool_calls=[
                {
                    "id": "call_price",
                    "type": "function",
                    "function": {"name": "get_current_stock_price", "arguments": '{"symbol":"NVDA"}'},
                }
            ],
        ),
        ModelResponse(role="assistant", content="Sample quote"),
    ]
    run_example("00_quickstart/agent_with_tools.py")
    assert ticker.call_args.args == ("NVDA",)
    assert "get_current_stock_price" in capsys.readouterr().out
    assert any("123.45" in str(m.content) for m in invoke.call_args.kwargs["messages"] if m.role == "tool")


def test_guardrails_only_send_the_normal_question(invoke, capsys):
    run_example("02_agents/07_guardrails/research_guardrails.py")
    invoke.assert_called_once()
    output = capsys.readouterr().out
    questions = [m.content for m in invoke.call_args.kwargs["messages"] if m.role == "user"]
    assert questions == ["Give me two questions to ask about a quarterly report."]
    assert "Research question: Sample answer" in output
    for label in ("Personal information", "Prompt injection", "Spam"):
        assert f"{label} (ERROR):" in output


def test_storage_restores_the_question_in_a_new_agent(invoke):
    run_example("02_agents/04_state_and_session/research_session.py")
    assert invoke.call_count == 2
    invoke.reset_mock()

    run_example("02_agents/04_state_and_session/research_session.py")
    invoke.assert_called_once()
    history = invoke.call_args.kwargs["messages"]
    assert any("revenue growth" in str(message.content) for message in history if message.role == "user")


@pytest.mark.parametrize("invalid", ["{bad", {"ticker": "bad ticker"}, {"ticker": "AAPL", "analysis_type": "unknown"}])
def test_typed_request_rejects_bad_input_before_a_model_call(invoke, invalid):
    pytest.importorskip("yfinance")
    module = runpy.run_path(str(COOKBOOK / "02_agents/01_input_output/typed_research_request.py"))
    with pytest.raises(ValueError):
        module["agent_with_typed_input_output"].run(invalid)
    invoke.assert_not_called()


def test_workflow_stops_when_the_first_model_fails(invoke):
    pytest.importorskip("yfinance")
    invoke.side_effect = RuntimeError("Example outage")
    with pytest.raises(RuntimeError, match="Example outage"):
        run_example("00_quickstart/workflow.py")
    invoke.assert_called_once()
