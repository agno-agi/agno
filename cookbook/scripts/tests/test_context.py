"""Run the FAQ and verify opt-in Slack tool registration without calling providers."""

import asyncio
import runpy
import sys
from pathlib import Path

import pytest

CONTEXT = Path(__file__).resolve().parents[2] / "12_context"
FAQ = CONTEXT / "00_quickstart/faq.py"
SLACK = CONTEXT / "03_slack"


@pytest.mark.parametrize(
    "question,expected",
    [
        ([], "30 days"),
        (["When is SHIPPING?"], "2-3 business days"),
        (["Do you accept gift cards?"], "No FAQ entry"),
    ],
)
def test_faq_without_model(question, expected, capsys, monkeypatch):
    from agno.agent import Agent

    def unexpected_agent(*args, **kwargs):
        pytest.fail("The offline FAQ should answer without an agent.")

    monkeypatch.setattr(Agent, "__init__", unexpected_agent)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", [str(FAQ), *question])
    namespace = runpy.run_path(str(FAQ), run_name="__main__")
    output = capsys.readouterr().out
    assert "3 entries" in output and expected in output

    provider = namespace["FAQContextProvider"](id="faq")
    assert provider.status() == asyncio.run(provider.astatus())
    assert provider.query("hours") == asyncio.run(provider.aquery("hours"))
    assert [tool.name for tool in provider.get_tools()] == ["query_faq"]


@pytest.mark.parametrize("script", ["channel_summary.py", "engineering_briefing.py"])
def test_slack_requires_a_destination_to_post(script, capsys, monkeypatch):
    path = SLACK / script
    monkeypatch.setenv("SLACK_WRITE_CHANNEL", "   ")
    monkeypatch.setattr(sys, "argv", [str(path), "--post"])
    with pytest.raises(SystemExit) as error:
        runpy.run_path(str(path), run_name="__main__")
    assert error.value.code == 2
    assert "SLACK_WRITE_CHANNEL" in capsys.readouterr().err


@pytest.mark.parametrize("script", ["channel_summary.py", "engineering_briefing.py"])
@pytest.mark.parametrize("post", [False, True])
def test_slack_posting_is_opt_in(script, post, monkeypatch):
    from agno.agent import Agent

    calls = []

    async def capture(self, message, **kwargs):
        calls.append(({tool.name for tool in self.tools}, message))

    path = SLACK / script
    monkeypatch.setattr(Agent, "aprint_response", capture)
    monkeypatch.setenv("SLACK_BOT_TOKEN", "offline")
    monkeypatch.setenv("SLACK_WRITE_CHANNEL", "#test-destination")
    monkeypatch.setattr(sys, "argv", [str(path)] + (["--post"] if post else []))
    runpy.run_path(str(path), run_name="__main__")

    assert calls
    for tools, _ in calls:
        assert "query_slack" in tools
        assert ("update_slack" in tools) is post
    assert ("#test-destination" in calls[-1][1]) is post
