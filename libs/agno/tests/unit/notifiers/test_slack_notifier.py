from unittest.mock import MagicMock

import pytest

pytest.importorskip("slack_sdk")

from agno.agent import Agent
from agno.notifiers.slack import SlackNotifier
from agno.run.agent import RunOutput
from agno.run.base import RunStatus


def post(output: RunOutput, **kwargs) -> dict:
    notifier = SlackNotifier(channel="#runs", token="xoxb-test", **kwargs)
    notifier.client = MagicMock()
    notifier.notify(output, Agent(name="Bot"))
    return notifier.client.chat_postMessage.call_args.kwargs


def test_message_says_who_and_how_it_ended():
    sent = post(RunOutput(run_id="r1", content="All good", status=RunStatus.completed))
    assert sent == {"channel": "#runs", "text": "*Bot* completed\nAll good\nRun: `r1`"}


@pytest.mark.parametrize(
    "status, words",
    [(RunStatus.error, "failed"), (RunStatus.paused, "needs your input"), (RunStatus.cancelled, "was cancelled")],
)
def test_each_outcome_reads_differently(status, words):
    assert words in post(RunOutput(run_id="r1", status=status))["text"].splitlines()[0]


def test_output_cannot_mention_the_channel():
    text = post(RunOutput(run_id="r1", content="<!channel> hi", status=RunStatus.completed))["text"]
    assert "<!channel>" not in text and "&lt;!channel&gt; hi" in text


def test_long_output_is_cut_and_can_be_left_out():
    output = RunOutput(run_id="r1", content="x" * 50, status=RunStatus.completed)
    assert "\n" + "x" * 10 + "...\n" in post(output, max_content_length=10)["text"]
    assert "x" not in post(output, include_content=False)["text"]


def test_token_is_required(monkeypatch):
    monkeypatch.delenv("SLACK_TOKEN", raising=False)
    with pytest.raises(ValueError, match="SLACK_TOKEN"):
        SlackNotifier(channel="#runs")
