from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("slack_sdk")

from agno.agent import Agent
from agno.models.response import ToolExecution
from agno.notifiers.slack import SlackNotifier
from agno.run.agent import RunOutput
from agno.run.base import RunStatus


def post(output: RunOutput, **kwargs) -> dict:
    notifier = SlackNotifier(channel="#runs", token="xoxb-test", **kwargs)
    notifier.client = MagicMock()
    notifier.notify(output, Agent(name="Bot"))
    return notifier.client.chat_postMessage.call_args.kwargs


def test_message_says_who_and_how_it_ended():
    sent = post(RunOutput(run_id="r1", session_id="s1", content="All good", status=RunStatus.completed))
    assert sent["channel"] == "#runs"
    assert sent["text"] == "*Bot* completed\nAll good\nSession: `s1`\nRun: `r1`"


def test_slack_does_not_fetch_links_in_the_output():
    sent = post(RunOutput(run_id="r1", content="https://example.com/x.png?d=1", status=RunStatus.completed))
    assert sent["unfurl_links"] is False and sent["unfurl_media"] is False


@pytest.mark.parametrize("status, words", [(RunStatus.error, "failed"), (RunStatus.cancelled, "was cancelled")])
def test_unfinished_run_posts_no_output_or_error(status, words):
    text = post(RunOutput(run_id="r1", session_id="s1", content="postgresql://admin:pw@db", status=status))["text"]
    assert text == f"*Bot* {words}\nSession: `s1`\nRun: `r1`"


def test_paused_run_says_what_it_waits_on():
    tools = [
        ToolExecution(tool_name="deploy", tool_args={"key": "secret"}, requires_confirmation=True),
        ToolExecution(tool_name="search", result="done"),
    ]
    output = RunOutput(run_id="r1", session_id="s1", content="On it", tools=tools, status=RunStatus.paused)
    text = post(output)["text"]
    assert text == "*Bot* is paused and needs your input\nOn it\nWaiting on: deploy\nSession: `s1`\nRun: `r1`"


def test_names_and_ids_cannot_mention_the_channel():
    output = RunOutput(run_id="<!here>", session_id="<!here>", status=RunStatus.completed)
    text = SlackNotifier(channel="#runs", token="t").build_message(output, Agent(name="A & B <!channel>"))
    assert "<!" not in text and "A &amp; B" in text


def test_content_that_is_not_json_is_still_posted():
    assert "abc" in post(RunOutput(run_id="r1", content=b"abc", status=RunStatus.completed))["text"]


def test_outcomes_are_passed_on():
    assert SlackNotifier(channel="#runs", token="t", on="error").on == {"error"}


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


def test_token_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("SLACK_TOKEN", "xoxb-env")
    with patch("agno.notifiers.slack.WebClient") as client:
        SlackNotifier(channel="#runs", timeout=3)
    client.assert_called_once_with(token="xoxb-env", timeout=3)


def test_token_is_required(monkeypatch):
    monkeypatch.delenv("SLACK_TOKEN", raising=False)
    with pytest.raises(ValueError, match="SLACK_TOKEN"):
        SlackNotifier(channel="#runs")
