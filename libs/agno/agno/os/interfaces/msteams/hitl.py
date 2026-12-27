import json
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Literal, Optional, get_args, get_origin

from agno.os.interfaces.msteams.formatting import MESSAGE_LIMIT_BYTES
from agno.os.interfaces.msteams.helpers import (
    ActionSet,
    AdaptiveCard,
    Choice,
    ChoiceSetInput,
    ExecuteAction,
    NumberInput,
    RichTextBlock,
    TextInput,
    TextRun,
    ToggleInput,
    ToggleVisibilityAction,
)
from agno.run.agent import RunOutput
from agno.run.requirement import RunRequirement
from agno.tools.function import UserInputField

# For text the model wrote; input values are never cut
_MAX_DISPLAY_CHARS = 1_000

_LABELS = {
    "confirmation": "Awaiting approval of {tool}",
    "user_input": "Awaiting input for {tool}",
    "user_feedback": "Awaiting feedback",
    "external_execution": "Awaiting output for {tool}",
}


def _tool_name(requirement: RunRequirement) -> str:
    tool = requirement.tool_execution
    return (tool.tool_name if tool else None) or "tool"


def waiting_lines(run: RunOutput) -> List[str]:
    return [_LABELS[r.pause_type].format(tool=_tool_name(r)) for r in run.active_requirements]


def _inert(text: Optional[str]) -> RichTextBlock:
    # A TextRun, unlike a TextBlock, shows its text as written: no markdown and no links
    return RichTextBlock(inlines=[TextRun(text=(text or "")[:_MAX_DISPLAY_CHARS])])


def _prefill(value: Any) -> Optional[str]:
    """A value the model gave, as the text a card input holds."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _number_prefill(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _is_choice(field_type: Any) -> bool:
    return get_origin(field_type) is Literal or (isinstance(field_type, type) and issubclass(field_type, Enum))


def _field_type(input_field: UserInputField) -> Any:
    """The type the card asks for and the answer converts to, the same in a live run and a reloaded one."""
    if _is_choice(input_field.field_type):
        return input_field.field_type
    # A reload keeps only the names core knows, so a typed list such as List[int] reads as str either way
    return UserInputField.from_dict(input_field.to_dict()).field_type


@dataclass
class Answers:
    """A Submit's checked answers, each keyed by requirement id."""

    decisions: Dict[str, bool] = field(default_factory=dict)  # True approves
    reasons: Dict[str, str] = field(default_factory=dict)  # rejections only
    inputs: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    results: Dict[str, str] = field(default_factory=dict)
    picks: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)  # question text -> option labels


def _call(name: str, values: Dict[str, Any]) -> str:
    shown = ", ".join(f"{k}={json.dumps(v, ensure_ascii=False, default=str)}" for k, v in values.items())
    return f"{name}({shown})"


def _choice_values(field_type: Any) -> List[str]:
    members = get_args(field_type) if get_origin(field_type) is Literal else list(field_type)
    return [text for text in map(_prefill, members) if text is not None]


def _input(input_id: str, input_field: UserInputField) -> Any:
    field_type = _field_type(input_field)
    if _is_choice(field_type):
        # The pick reaches the tool as text, as in Slack
        choices = [Choice(title=text[:_MAX_DISPLAY_CHARS], value=text) for text in _choice_values(field_type)]
        return ChoiceSetInput(
            id=input_id, label=input_field.name, choices=choices, value=_prefill(input_field.value), is_required=True
        )
    if field_type is bool:
        # Never required: a required toggle only passes when it is switched on
        return ToggleInput(
            id=input_id,
            label=input_field.name,
            title=input_field.name,
            value_on="true",
            value_off="false",
            value=_prefill(input_field.value),
        )
    if field_type in (int, float):
        return NumberInput(
            id=input_id, label=input_field.name, value=_number_prefill(input_field.value), is_required=True
        )
    return TextInput(
        id=input_id,
        label=input_field.name,
        value=_prefill(input_field.value),
        is_multiline=field_type in (list, dict),
        is_required=True,
    )


def _confirmation_rows(req: RunRequirement) -> List[Any]:
    return [
        ChoiceSetInput(
            id=f"{req.id}.decision",
            style="expanded",
            is_required=True,
            choices=[Choice(title="Approve", value="approve"), Choice(title="Reject", value="reject")],
        ),
        ActionSet(actions=[ToggleVisibilityAction(title="Add a reason", target_elements=[f"{req.id}.reason"])]),
        TextInput(id=f"{req.id}.reason", is_multiline=True, is_visible=False),
    ]


def _user_input_rows(req: RunRequirement) -> List[Any]:
    rows: List[Any] = []
    for input_field in req.user_input_schema or []:
        if input_field.description:
            rows.append(_inert(input_field.description))
        rows.append(_input(f"{req.id}.field.{input_field.name}", input_field))
    return rows


def _external_rows(req: RunRequirement) -> List[Any]:
    return [TextInput(id=f"{req.id}.result", label="Result", is_multiline=True, is_required=True)]


def _feedback_rows(req: RunRequirement) -> List[Any]:
    rows: List[Any] = []
    for q, question in enumerate(req.user_feedback_schema or []):
        rows.append(_inert(question.question))
        # A question without options is answered with no picks
        if question.options:
            # Sent back by position, so a label may contain a comma
            choices = [Choice(title=o.label[:_MAX_DISPLAY_CHARS], value=str(i)) for i, o in enumerate(question.options)]
            rows.append(
                ChoiceSetInput(
                    id=f"{req.id}.feedback.{q}",
                    is_multi_select=question.multi_select,
                    is_required=True,
                    choices=choices,
                )
            )
    return rows


_ROWS: Dict[str, Callable[[RunRequirement], List[Any]]] = {
    "confirmation": _confirmation_rows,
    "user_input": _user_input_rows,
    "external_execution": _external_rows,
    "user_feedback": _feedback_rows,
}


def pause_card(run: RunOutput, session_id: str) -> Optional[AdaptiveCard]:
    """The card that answers every active requirement of a paused run; None when one card can't."""
    requirements = run.active_requirements
    if not requirements:
        return None
    body: List[Any] = []
    for req in requirements:
        tool = req.tool_execution
        rows = _ROWS.get(req.pause_type)
        # Approvals, a tool's own mid-call question and a resumed call are answered outside the card
        if (
            tool is None
            or rows is None
            or any(value is not None for value in (tool.approval_type, tool.pause_source, tool.resume_state))
        ):
            return None
        if req.pause_type == "user_input" and not req.user_input_schema:
            return None
        body.append(_inert(_call(_tool_name(req), tool.tool_args or {})))
        body.extend(rows(req))
    submit = ExecuteAction(
        title="Submit",
        verb="submit",
        data={
            "agno_hitl": 1,
            "run_id": run.run_id,
            "session_id": session_id,
            "requirement_ids": [req.id for req in requirements],
        },
        associated_inputs="auto",
    )
    card = AdaptiveCard(version="1.5", body=body, actions=[submit])
    # The JSON the SDK's client posts (unescaped and compact), counted in UTF-16 as Teams counts a message
    card_json = json.dumps(card.model_dump(by_alias=True, exclude_none=True), ensure_ascii=False, separators=(",", ":"))
    if len(card_json.encode("utf-16-le")) > MESSAGE_LIMIT_BYTES:
        return None
    return card


def result_card(requirements: List[RunRequirement], answers: Answers, answered_by: Optional[str]) -> AdaptiveCard:
    """The read-only card an answered card becomes; reasons are not shown."""
    body = [_inert(f"Answered by {answered_by}" if answered_by else "Answered")]
    for req in requirements:
        name = _tool_name(req)
        if req.pause_type == "confirmation":
            tool_args = req.tool_execution.tool_args if req.tool_execution else None
            verdict = "Approved" if answers.decisions[req.id] else "Rejected"
            body.append(_inert(f"{verdict}: {_call(name, tool_args or {})}"))
            continue
        if req.pause_type == "user_input":
            submitted = answers.inputs[req.id]
        elif req.pause_type == "external_execution":
            submitted = {"result": answers.results[req.id]}
        else:
            submitted = answers.picks[req.id]
        body.append(_inert(f"Submitted: {_call(name, submitted)}"))
    return AdaptiveCard(version="1.5", body=body)


def note_card(text: str) -> AdaptiveCard:
    return AdaptiveCard(version="1.5", body=[_inert(text)])
