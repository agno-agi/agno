"""Declarative, thread-local Slack replies. Only Agno builds Block Kit and action IDs."""

from __future__ import annotations

from html import escape
from typing import TYPE_CHECKING, Annotated, Any, Dict, List, Literal, Optional, Union

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    StringConstraints,
    ValidationError,
    model_validator,
)
from slack_sdk.errors import SlackApiError

from agno.os.interfaces.slack.helpers import slack_error_code

if TYPE_CHECKING:
    from agno.os.interfaces.slack.context import EventContext

VIEW_FENCE = "```slack-view"
CHOICE_PREFIX = "agno_view_choice:"
VIEW_FORMAT = (
    "Use ordinary Markdown by default. For a requested chart, dashboard, generated view or interactive choices, "
    "return only one ```slack-view fenced JSON object, ending with ``` on its own line. "
    'Shape: {"title":"...","summary":"...","metrics":{"label":"value"},'
    '"charts":[{"type":"bar","title":"...","labels":["A","B"],"series":{"Count":[2,3]}}],'
    '"table":[["Heading","Heading"],["value","value"]],"sections":{"heading":"detail"},'
    '"question":"...","choices":["Option A","Option B"]}. Only title required. Omit unused fields. '
    "Plain strings, no Markdown inside. Use only known data. Up to two bar/line/area/pie charts, 20 labels, "
    "20 characters per label or series name. Pie: one positive series, up to 12 labels. "
    "Choices are 2-5 short conversational answers (30 characters each) to a question, never approvals or commands."
)

_Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
_Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
_Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
_Choice = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
_Number = Union[StrictInt, StrictFloat]


def _plain(text: str) -> Dict[str, Any]:
    return {"type": "plain_text", "text": text, "emoji": False}


class SlackChart(BaseModel):
    """A native Slack chart. Each series supplies one number per label, in order."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    type: Literal["bar", "line", "area", "pie"]
    title: _Title
    labels: List[_Short] = Field(min_length=1, max_length=20)
    series: Dict[_Short, List[_Number]] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def _check_series(self) -> SlackChart:
        if len(set(self.labels)) != len(self.labels) or any(len(v) != len(self.labels) for v in self.series.values()):
            raise ValueError("Each series needs one value per unique label")
        if self.type == "pie" and (
            len(self.series) != 1 or len(self.labels) > 12 or min(next(iter(self.series.values()))) <= 0
        ):
            raise ValueError("Pie charts need one positive series with at most 12 segments")
        return self

    def block(self) -> Dict[str, Any]:
        series = [
            {"name": name, "data": [{"label": label, "value": value} for label, value in zip(self.labels, values)]}
            for name, values in self.series.items()
        ]
        chart: Dict[str, Any] = {"type": self.type}
        if self.type == "pie":
            chart["segments"] = series[0]["data"]
        else:
            chart.update(series=series, axis_config={"categories": self.labels})
        return {"type": "data_visualization", "title": self.title, "chart": chart}

    def text(self) -> str:
        lines = [self.title]
        for name, values in self.series.items():
            lines.append(name + " — " + ", ".join(f"{label}: {value}" for label, value in zip(self.labels, values)))
        return "\n".join(lines)


class SlackView(BaseModel):
    """A shared Slack reply with optional metrics, charts, table, details and follow-up choices."""

    model_config = ConfigDict(extra="forbid")
    title: _Title
    summary: Optional[_Text] = None
    metrics: Dict[_Title, Annotated[str, StringConstraints(min_length=1, max_length=100)]] = Field(
        default_factory=dict, max_length=10
    )
    charts: List[SlackChart] = Field(default_factory=list, max_length=2)
    table: List[List[_Text]] = Field(default_factory=list, max_length=100)
    sections: Dict[_Title, _Text] = Field(default_factory=dict, max_length=10)
    question: Optional[_Text] = None
    choices: List[_Choice] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def _check_view(self) -> SlackView:
        if self.table and (
            not 1 <= len(self.table[0]) <= 20 or any(len(row) != len(self.table[0]) for row in self.table)
        ):
            raise ValueError("Use a rectangular table with 1-20 columns")
        if self.choices and (not self.question or len(self.choices) < 2 or len(set(self.choices)) != len(self.choices)):
            raise ValueError("Give a question and at least two distinct choices")
        if any(not label.isprintable() or any(c in label for c in "<>&") for label in self.choices):
            raise ValueError("Use plain, single-line choice labels")
        if len(self.text()) > 12000:
            raise ValueError("Keep the view within 12,000 fallback characters")
        return self

    def to_markdown(self) -> str:
        """Return the complete reply for an Agno agent or workflow."""
        return f"{VIEW_FENCE}\n{self.model_dump_json(exclude_defaults=True)}\n```"

    def text(self) -> str:
        lines = [self.title, self.summary or ""]
        lines.extend(f"{k}: {v}" for k, v in self.metrics.items())
        lines.extend(chart.text() for chart in self.charts)
        lines.extend(", ".join(row) for row in self.table)
        lines.extend(f"{k}: {v}" for k, v in self.sections.items())
        if self.question:
            lines.append(self.question)
        if self.choices:
            lines.append(" / ".join(self.choices))
        return escape("\n• ".join(filter(None, lines)), quote=False)

    def blocks(self, owner: str) -> List[Dict[str, Any]]:
        blocks: List[Dict[str, Any]] = [{"type": "header", "text": _plain(self.title)}]
        if self.summary:
            blocks.append({"type": "section", "text": _plain(self.summary)})
        if self.metrics:
            blocks.append({"type": "section", "fields": [_plain(f"{k}\n{v}") for k, v in self.metrics.items()]})
        blocks.extend(chart.block() for chart in self.charts)
        if self.table:
            blocks.append(
                {"type": "table", "rows": [[{"type": "raw_text", "text": c} for c in row] for row in self.table]}
            )
        for heading, detail in self.sections.items():
            blocks.append({"type": "section", "text": _plain(f"{heading}\n{detail}")})
        if self.question:
            blocks.append({"type": "section", "text": _plain(self.question)})
        if self.choices and owner:
            blocks.append(
                {
                    "type": "actions",
                    "elements": [
                        {
                            "type": "button",
                            "text": _plain(label),
                            "action_id": f"{CHOICE_PREFIX}{i}",
                            "value": owner,
                            "confirm": {
                                "title": _plain("Send this answer?"),
                                "text": _plain(f"Send “I chose {label}” to the agent in this thread."),
                                "confirm": _plain("Send"),
                                "deny": _plain("Cancel"),
                            },
                        }
                        for i, label in enumerate(self.choices)
                    ],
                }
            )
        return blocks


def is_view_prefix(content: str) -> bool:
    prefix = content.lstrip()
    return VIEW_FENCE.startswith(prefix) or prefix.startswith(VIEW_FENCE + "\n") or prefix.startswith(VIEW_FENCE + "\r")


def parse_view(content: str) -> Optional[SlackView]:
    """Only an entire marked reply can render controls. Examples inside prose remain code."""
    body = content.strip()
    if not body.startswith((VIEW_FENCE + "\n", VIEW_FENCE + "\r")):
        return None
    if not body.endswith("```"):
        return SlackView(title="Incomplete view", summary="Ask for the data again as a table.")
    try:
        return SlackView.model_validate_json(body[len(VIEW_FENCE) : -3].strip())
    except ValidationError:
        # Never post malformed model output as controls or leak a partially generated payload.
        return SlackView(title="Unable to display this view", summary="Ask for fewer items or a plain table.")


async def post_view(client: Any, event: EventContext, view: SlackView, metadata: Optional[Dict[str, Any]]) -> None:
    """Retry without blocks only if Slack explicitly rejected the layout."""
    kwargs: Dict[str, Any] = dict(
        channel=event.channel,
        thread_ts=event.thread_ts,
        text=view.text(),
        mrkdwn=False,
        link_names=False,
        parse="none",
        unfurl_links=False,
        unfurl_media=False,
    )
    if metadata:
        kwargs["metadata"] = metadata
    try:
        await client.chat_postMessage(**kwargs, blocks=view.blocks(event.owner))
    except SlackApiError as exc:
        if slack_error_code(exc) not in {
            "invalid_blocks",
            "invalid_blocks_format",
            "msg_blocks_too_long",
            "invalid_arguments",
        }:
            raise
        await client.chat_postMessage(**kwargs)
