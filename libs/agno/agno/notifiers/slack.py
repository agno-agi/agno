"""Post to Slack when a run ends."""

from os import getenv
from typing import TYPE_CHECKING, Iterable, List, Optional, Union

from agno.notifiers.base import Notifier, NotifyOn
from agno.run.agent import RunOutput
from agno.run.base import RunStatus

if TYPE_CHECKING:
    from agno.agent.agent import Agent

try:
    from slack_sdk import WebClient
except ImportError:
    raise ImportError("SlackNotifier requires the `slack_sdk` package. Run `pip install slack-sdk` to install it.")

_OUTCOMES = {
    RunStatus.completed: "completed",
    RunStatus.error: "failed",
    RunStatus.paused: "is paused and needs your input",
    RunStatus.cancelled: "was cancelled",
}


def _escape(text: str) -> str:
    # Unescaped, model output such as <!channel> would alert everyone in the channel
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _content(run_output: RunOutput) -> str:
    if run_output.content is None:
        return ""
    try:
        return run_output.get_content_as_string().strip()
    except TypeError:
        # Content that is not JSON, such as bytes
        return str(run_output.content).strip()


class SlackNotifier(Notifier):
    """Posts a message to a Slack channel when a run ends.

    Only a completed or paused run posts its output. An error can hold credentials, and the output of a failed or
    cancelled run can be what a guardrail blocked or never saw. Override `build_message` to post more.

    Args:
        channel: Channel ID or name. The bot needs the `chat:write` scope and must be in the channel.
        on: The outcomes to notify for. Defaults to completed, error and paused.
        token: Slack bot token. Defaults to the SLACK_TOKEN environment variable.
        include_content: Include the output of a completed or paused run in the message.
        max_content_length: Characters of the output to include before it is cut.
        timeout: Seconds to wait for Slack, per attempt. The client tries a dropped connection a second time.
    """

    def __init__(
        self,
        channel: str,
        on: Optional[Union[NotifyOn, Iterable[NotifyOn]]] = None,
        token: Optional[str] = None,
        include_content: bool = True,
        max_content_length: int = 500,
        timeout: int = 10,
    ):
        super().__init__(on=on)
        token = token or getenv("SLACK_TOKEN")
        if not token:
            raise ValueError("SLACK_TOKEN is not set")
        self.channel = channel
        self.include_content = include_content
        self.max_content_length = max_content_length
        self.client = WebClient(token=token, timeout=timeout)

    def build_message(self, run_output: RunOutput, agent: "Agent") -> str:
        """The text to post. Override to change it."""
        name = agent.name or agent.id or "Agent"
        outcome = _OUTCOMES[RunStatus(run_output.status)]
        lines = [f"*{_escape(name)}* {outcome}"]
        if self.include_content and run_output.status in (RunStatus.completed, RunStatus.paused):
            content = _content(run_output)
            if len(content) > self.max_content_length:
                content = content[: self.max_content_length].rstrip() + "..."
            if content:
                lines.append(_escape(content))
        if run_output.status == RunStatus.paused:
            waiting: List[str] = [
                tool.tool_name for tool in run_output.tools or [] if tool.is_paused and tool.tool_name
            ]
            if waiting:
                lines.append(f"Waiting on: {_escape(', '.join(waiting))}")
        # Reading or resuming a run takes both
        lines.append(f"Session: `{_escape(str(run_output.session_id))}`")
        lines.append(f"Run: `{_escape(str(run_output.run_id))}`")
        return "\n".join(lines)

    def notify(self, run_output: RunOutput, agent: "Agent") -> None:
        # Slack fetches the links it previews, so a link in the output could send data out before anyone clicks it
        self.client.chat_postMessage(
            channel=self.channel, text=self.build_message(run_output, agent), unfurl_links=False, unfurl_media=False
        )
