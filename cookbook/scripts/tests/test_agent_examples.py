"""Check agent cookbook behavior with local fixtures."""

import runpy
from pathlib import Path

import pytest
from pydantic import ValidationError

AGENTS = Path(__file__).resolve().parents[2] / "02_agents"


@pytest.mark.parametrize(
    "status, price",
    [
        ("available", None),
        ("unavailable", 12.5),
        ("available", 0),
        ("available", float("inf")),
    ],
)
def test_invalid_quotes_cannot_reach_the_total(status, price):
    pytest.importorskip("yfinance")
    example = runpy.run_path(str(AGENTS / "01_input_output/structured_quote.py"))
    with pytest.raises(ValidationError):
        example["StockAnalysis"](
            ticker="NVDA", current_price=price, status=status, summary="Fixture"
        )


def test_support_replays_the_first_turn(monkeypatch, tmp_path):
    pytest.importorskip("sqlalchemy")
    model = pytest.importorskip("agno.models.openai").OpenAIResponses
    from agno.models.response import ModelResponse

    calls = []

    def answer(self, messages, **kwargs):
        assert self.store is False
        calls.append([message.content for message in messages])
        return ModelResponse(
            role="assistant", content="Phone" if len(calls) == 1 else "Email"
        )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setattr(model, "invoke", answer)
    runpy.run_path(
        str(AGENTS / "02_context_management/support_context.py"), run_name="__main__"
    )
    assert len(calls) == 2
    assert calls[1][-3:] == [
        "Can I call support?",
        "Phone",
        "What other option do I have?",
    ]
