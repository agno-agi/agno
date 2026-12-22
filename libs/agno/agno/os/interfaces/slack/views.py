"""Declarative, thread-local Slack replies. Only Agno builds Block Kit and action IDs."""

from __future__ import annotations

import json
import re
from functools import partial
from typing import TYPE_CHECKING, Annotated, Any, Container, Dict, List, Literal, Optional, Tuple, Union

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from slack_sdk.errors import SlackApiError
from slack_sdk.models.blocks import (
    ActionsBlock,
    ConfirmObject,
    HeaderBlock,
    RawTextObject,
    SectionBlock,
    TableBlock,
)
from slack_sdk.models.blocks.basic_components import PlainTextObject
from slack_sdk.models.blocks.block_elements import ButtonElement

from agno.os.interfaces.slack.helpers import (
    REJECTED_LAYOUT_CODES,
    escape_slack_text,
    page_url,
    slack_delivery_kwargs,
    slack_error_code,
)
from agno.os.interfaces.slack.ids import (
    VIEW_CHOICE_LIMIT,
    parse_view_choice_block_id,
    view_choice_action_id,
    view_choice_block_id,
)
from agno.os.interfaces.slack.types import block_to_dict, truncate

if TYPE_CHECKING:
    from agno.os.interfaces.slack.context import EventContext

VIEW_FENCE = "```slack-view"
VIEW_FORMAT = (
    "Use ordinary Markdown by default. For a requested chart, dashboard, generated view or interactive choices, "
    "return only one ```slack-view fenced JSON object, ending with ``` on its own line. "
    'Shape: {"title":"...","summary":"...","metrics":{"label":"value"},'
    '"charts":[{"type":"bar","title":"...","labels":["A","B"],"series":{"Count":[2,3]}}],'
    '"table":[["Heading","Heading"],["value","value"]],"sections":{"heading":"detail"},'
    '"question":"...","choices":["Option A","Option B"]}. Only title required. Omit unused fields. '
    "Plain strings, no Markdown inside. Use only known data. Up to two bar/line/area/pie charts, 20 labels, "
    "20 characters per label or series name. Pie: one positive series, up to 12 labels. "
    "Choices are 2-5 short conversational answers (30 characters each) to a question, never approvals or commands. "
    "When facts come from web pages, cite each page in the summary, as in ordinary text. Never add a section or text "
    "that only names sources: the cited pages are listed under the view."
)
_CITED_URL = r'https?://(?:[^"\s()]|\([^"\s()]*\))*'
_CITED_LINK = rf'\[[^\]"]*\]\({_CITED_URL}\)'
# A model's citation inside a text, e.g. " ([a.example](https://a.example/x))"; the page is listed under the view
_CITATION = re.compile(rf" ?\({_CITED_LINK}(?:[,;] {_CITED_LINK})*\)")

# Slack rejects a longer label or title, so it is shortened instead of losing the whole view.
_LABEL_LIMIT = 20
_TITLE_LIMIT = 50
# Slack refuses a table with more text, so a longer one posts its data as text
_TABLE_CHAR_LIMIT = 10_000
# The view's text version, which Slack receives with its blocks
_FALLBACK_CHAR_LIMIT = 12_000


def _as_text(value: Any) -> Any:
    # Models often write a count as a number where the view shows text, such as a table cell.
    return str(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else value


_Short = Annotated[
    str,
    BeforeValidator(_as_text),
    StringConstraints(strip_whitespace=True, min_length=1),
    AfterValidator(partial(truncate, limit=_LABEL_LIMIT)),
]
_Title = Annotated[
    str,
    BeforeValidator(_as_text),
    StringConstraints(strip_whitespace=True, min_length=1),
    AfterValidator(partial(truncate, limit=_TITLE_LIMIT)),
]
_Text = Annotated[
    str, BeforeValidator(_as_text), StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)
]
# A table cell may be empty, as a row with no note.
_Cell = Annotated[str, BeforeValidator(_as_text), StringConstraints(strip_whitespace=True, max_length=1500)]
_Choice = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
_Number = Union[StrictInt, StrictFloat]


def _plain(text: str) -> PlainTextObject:
    return PlainTextObject(text=text, emoji=False)


class SlackChart(BaseModel):
    """A native Slack chart. Each series supplies one number per label, in order."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    type: Literal["bar", "line", "area", "pie"]
    title: _Title
    labels: List[_Short] = Field(min_length=1, max_length=20)
    series: Dict[_Short, List[_Number]] = Field(min_length=1, max_length=12)

    @field_validator("series", mode="before")
    @classmethod
    def _check_names(cls, value: Any) -> Any:
        # Names alike once shortened would merge into one series and lose the other's numbers.
        if isinstance(value, dict) and len({truncate(str(k).strip(), _LABEL_LIMIT) for k in value}) != len(value):
            raise ValueError("Give each series a name that differs within 20 characters")
        return value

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
        # Chart block shipped in Slack API but slack_sdk lacks model class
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
    metrics: Dict[
        _Title, Annotated[str, BeforeValidator(_as_text), StringConstraints(min_length=1, max_length=100)]
    ] = Field(default_factory=dict, max_length=10)
    charts: List[SlackChart] = Field(default_factory=list, max_length=2)
    table: List[List[_Cell]] = Field(default_factory=list, max_length=100)
    sections: Dict[_Title, _Text] = Field(default_factory=dict, max_length=10)
    question: Optional[_Text] = None
    choices: List[_Choice] = Field(default_factory=list, max_length=VIEW_CHOICE_LIMIT)

    @model_validator(mode="after")
    def _check_view(self) -> SlackView:
        if self.table and (
            not 1 <= len(self.table[0]) <= 20 or any(len(row) != len(self.table[0]) for row in self.table)
        ):
            raise ValueError("Use a rectangular table with 1-20 columns")
        if sum(len(cell) for row in self.table for cell in row) > _TABLE_CHAR_LIMIT:
            raise ValueError("Keep the table within 10,000 characters")
        if self.choices and (not self.question or len(self.choices) < 2 or len(set(self.choices)) != len(self.choices)):
            raise ValueError("Give a question and at least two distinct choices")
        if any(not label.isprintable() or any(c in label for c in "<>&") for label in self.choices):
            raise ValueError("Use plain, single-line choice labels")
        if len(self.text()) > _FALLBACK_CHAR_LIMIT:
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
        return escape_slack_text("\n• ".join(filter(None, lines)))

    def blocks(self, owner: str) -> List[Dict[str, Any]]:
        blocks: List[Any] = [HeaderBlock(text=_plain(self.title))]
        if self.summary:
            blocks.append(SectionBlock(text=_plain(self.summary)))
        if self.metrics:
            blocks.append(SectionBlock(fields=[_plain(f"{k}\n{v}") for k, v in self.metrics.items()]))
        blocks.extend(chart.block() for chart in self.charts)
        if self.table:
            # Slack rejects an empty cell, and a space keeps its row.
            blocks.append(TableBlock(rows=[[RawTextObject(text=c or " ") for c in row] for row in self.table]))
        for heading, detail in self.sections.items():
            blocks.append(SectionBlock(text=_plain(f"{heading}\n{detail}")))
        if self.question:
            blocks.append(SectionBlock(text=_plain(self.question)))
        if self.choices and owner:
            blocks.append(
                ActionsBlock(
                    block_id=view_choice_block_id(owner),
                    elements=[
                        ButtonElement(
                            action_id=view_choice_action_id(i),
                            text=_plain(label),
                            value=owner,
                            confirm=ConfirmObject(
                                title=_plain("Send this answer?"),
                                text=_plain(f"Send “I chose {label}” to the agent in this thread."),
                                confirm=_plain("Send"),
                                deny=_plain("Cancel"),
                            ),
                        )
                        for i, label in enumerate(self.choices)
                    ],
                )
            )
        return [block_to_dict(b) for b in blocks]


_INCOMPLETE_VIEW = SlackView(title="Incomplete view", summary="Ask for the data again as a table.")


def is_view_prefix(content: str) -> bool:
    prefix = content.lstrip()
    return VIEW_FENCE.startswith(prefix) or prefix.startswith(VIEW_FENCE + "\n") or prefix.startswith(VIEW_FENCE + "\r")


def _fallback_text(data: Any) -> str:
    """The data of a view Slack cannot show, as plain lines, so the answer is not lost."""
    if not isinstance(data, dict):
        return escape_slack_text(str(data))
    lines: List[str] = []
    for value in data.values():
        if isinstance(value, dict):
            lines.extend(f"{k}: {v}" for k, v in value.items())
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    # A chart reads as one line per series, each number next to its label.
                    labels, series = item.get("labels"), item.get("series")
                    lines.append(str(item.get("title") or ""))
                    if isinstance(labels, list) and isinstance(series, dict):
                        lines.extend(
                            f"{name} — " + ", ".join(f"{label}: {v}" for label, v in zip(labels, values))
                            for name, values in series.items()
                            if isinstance(values, list)
                        )
                else:
                    lines.append(", ".join(map(str, item)) if isinstance(item, list) else str(item))
        else:
            lines.append(str(value))
    return escape_slack_text("\n• ".join(filter(None, lines)))


def _drop_listed(listed: Container[str], citation: "re.Match[str]") -> str:
    """Nothing for a citation whose pages are all listed under the view; any other link stays as written."""
    urls = re.findall(rf"\]\(({_CITED_URL})\)", citation[0])
    return "" if all(page_url(url) in listed for url in urls) else citation[0]


def parse_view(content: str, listed: Container[str] = ()) -> Tuple[Union[SlackView, str, None], str]:
    """Only an entire marked reply can render controls. Examples inside prose remain code.

    A view Slack cannot show returns its plain text instead. The text after the view's closing fence is
    returned with it. ``listed`` holds the pages shown under the view, so their citations leave its text.
    """
    body = content.strip()
    if not body.startswith((VIEW_FENCE + "\n", VIEW_FENCE + "\r")):
        return None, ""
    source = body[len(VIEW_FENCE) :].strip()
    try:
        _, end = json.JSONDecoder().raw_decode(source)
    except ValueError:
        # A closed view that is not JSON still reaches the reader as text.
        return (escape_slack_text(source[:-3].strip()) if body.endswith("```") else _INCOMPLETE_VIEW), ""
    # The view ends at its closing fence; text after it is posted after the view.
    after = source[end:].lstrip()
    if not after.startswith("```"):
        return _INCOMPLETE_VIEW, ""
    view = _CITATION.sub(partial(_drop_listed, listed), source[:end])
    try:
        return SlackView.model_validate_json(view), after[3:].strip()
    except ValidationError:
        # Never post malformed model output as controls; its data still reaches the reader as text.
        return _fallback_text(json.loads(view)), after[3:].strip()


def choice_owner(message: Dict[str, Any]) -> Optional[str]:
    """The Slack user a view's choices were offered to, while open or once answered; None for other messages."""
    for block in message.get("blocks") or []:
        owner = parse_view_choice_block_id(str(block.get("block_id") or ""))
        if owner:
            return owner
    return None


async def post_view(
    client: Any, event: EventContext, view: Union[SlackView, str], metadata: Optional[Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """Retry without blocks only if Slack explicitly rejected the layout. Returns the message Slack stored."""
    kwargs: Dict[str, Any] = dict(
        channel=event.channel,
        thread_ts=event.thread_ts,
        text=view if isinstance(view, str) else view.text(),
        **slack_delivery_kwargs(False, False, False),
    )
    if metadata:
        kwargs["metadata"] = metadata
    if isinstance(view, str):
        return (await client.chat_postMessage(**kwargs)).get("message")
    try:
        return (await client.chat_postMessage(**kwargs, blocks=view.blocks(event.owner))).get("message")
    except SlackApiError as exc:
        if slack_error_code(exc) not in REJECTED_LAYOUT_CODES:
            raise
        return (await client.chat_postMessage(**kwargs)).get("message")
