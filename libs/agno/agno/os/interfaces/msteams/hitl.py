import json
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Literal, NamedTuple, Optional, Tuple, get_args, get_origin

from pydantic import TypeAdapter

from agno.os.interfaces.msteams.formatting import MESSAGE_LIMIT_BYTES
from agno.os.interfaces.msteams.helpers import (
    ActionSet,
    AdaptiveCard,
    Choice,
    ChoiceSetInput,
    ExecuteAction,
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
    # Model text goes in a TextRun, never in a TextBlock, whose text Teams reads as markdown
    return RichTextBlock(inlines=[TextRun(text=_clip(text or ""))])


def _clip(text: str) -> str:
    # As Slack cuts display text: the "…" shows the person that the text goes on
    return text if len(text) <= _MAX_DISPLAY_CHARS else text[: _MAX_DISPLAY_CHARS - 1] + "…"


def _prefill(value: Any) -> Optional[str]:
    """A value the model gave, as the text a card input holds."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value)


def _number_prefill(value: Any) -> Optional[str]:
    """A number the model gave, as box text; empty unless it is a finite number."""
    try:
        finite = math.isfinite(float(value))
    except (TypeError, ValueError):
        return None
    return _prefill(value) if finite else None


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
        choices = [Choice(title=_clip(text), value=text) for text in _choice_values(field_type)]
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
    # Numbers get a text box too, as in Slack: the answer arrives exactly as typed and is checked on Submit
    number = field_type in (int, float)
    return TextInput(
        id=input_id,
        label=input_field.name,
        value=_number_prefill(input_field.value) if number else _prefill(input_field.value),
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
            choices = [Choice(title=_clip(o.label), value=str(i)) for i, o in enumerate(question.options)]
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


class SubmitData(NamedTuple):
    run_id: str
    session_id: str
    requirement_ids: List[str]
    card_id: str
    values: Dict[str, Any]


_DATA_KEYS = {"agno_hitl", "run_id", "session_id", "requirement_ids"}


def parse_submit(activity: dict) -> Optional[SubmitData]:
    """A person's Submit of an Agno card; None for any other invoke. Only its values are trusted, once checked."""
    value = activity.get("value")
    if activity.get("type") != "invoke" or activity.get("name") != "adaptiveCard/action" or not isinstance(value, dict):
        return None
    action = value.get("action")
    if value.get("trigger") not in (None, "manual") or not isinstance(action, dict) or action.get("verb") != "submit":
        return None
    data = action.get("data")
    if not isinstance(data, dict) or data.get("agno_hitl") != 1:
        return None
    run_id, session_id, requirement_ids = data.get("run_id"), data.get("session_id"), data.get("requirement_ids")
    # The card is edited through the id of the message it is in
    card_id = activity.get("replyToId")
    if not (
        isinstance(run_id, str)
        and isinstance(session_id, str)
        and isinstance(requirement_ids, list)
        and all(isinstance(i, str) for i in requirement_ids)
        and isinstance(card_id, str)
        and card_id
    ):
        return None
    values = {k: v for k, v in data.items() if k not in _DATA_KEYS}
    return SubmitData(run_id, session_id, requirement_ids, card_id, values)


_EXPECTED = {
    int: "a whole number",
    float: "a number",
    bool: "true or false",
    list: "a JSON list",
    dict: "a JSON object",
}


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _convert(field_type: Any, raw: Any) -> Any:
    # Dropdown picks are checked as text and sent as text, as in Slack; Teams enforces the choices
    if _is_choice(field_type):
        field_type = str
    if field_type is bool:
        if raw not in ("true", "false"):
            raise ValueError("not a toggle value")
        return raw == "true"
    if field_type in (list, dict):
        if not isinstance(raw, str):
            raise ValueError("not JSON text")
        return TypeAdapter(field_type).validate_json(raw)
    value = TypeAdapter(field_type).validate_python(raw)
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("not a finite number")
    return value


def _picks(raw: Any, labels: List[str]) -> Optional[List[str]]:
    """The labels of a question's picked option indices, sent as a list or as comma-separated text."""
    parts = raw.split(",") if isinstance(raw, str) else raw
    if not isinstance(parts, list) or not parts:
        return None
    try:
        indices = [int(part) for part in parts]
    except (TypeError, ValueError):
        return None
    if not all(0 <= i < len(labels) for i in indices):
        return None
    return [labels[i] for i in indices]


def collect_answers(requirements: List[RunRequirement], values: Dict[str, Any]) -> Tuple[Optional[Answers], List[str]]:
    """A Submit's values checked against the stored requirements: the answers, or every problem in Slack's words."""
    answers = Answers()
    problems: List[str] = []
    for req in requirements:
        rid = req.id
        if req.pause_type == "confirmation":
            decision = values.get(f"{rid}.decision")
            if decision not in ("approve", "reject"):
                problems.append(f"{_tool_name(req)}: Approval decision required")
                continue
            answers.decisions[rid] = decision == "approve"
            reason = values.get(f"{rid}.reason")
            if decision == "reject" and isinstance(reason, str) and not _is_blank(reason):
                answers.reasons[rid] = reason
        elif req.pause_type == "user_input":
            inputs = answers.inputs[rid] = {}
            for input_field in req.user_input_schema or []:
                raw = values.get(f"{rid}.field.{input_field.name}")
                # Every box is required, as in Slack, so no field is ever sent blank
                if _is_blank(raw):
                    problems.append(f"{input_field.name}: This field is required")
                    continue
                field_type = _field_type(input_field)
                try:
                    inputs[input_field.name] = _convert(field_type, raw)
                except ValueError:
                    problems.append(f"{input_field.name}: Must be {_EXPECTED.get(field_type, 'text')}")
        elif req.pause_type == "external_execution":
            result = values.get(f"{rid}.result")
            if not isinstance(result, str) or _is_blank(result):
                problems.append("result: Result must be non-empty")
                continue
            answers.results[rid] = result
        elif req.pause_type == "user_feedback":
            picks = answers.picks[rid] = {}
            for q, question in enumerate(req.user_feedback_schema or []):
                labels = [option.label for option in question.options or []]
                picked = _picks(values.get(f"{rid}.feedback.{q}"), labels) if labels else []
                if picked is None:
                    problems.append(f"{question.question}: No option selected")
                    continue
                picks[question.question] = picked
    return (None, problems) if problems else (answers, [])


def apply_answers(requirements: List[RunRequirement], answers: Answers) -> None:
    for req in requirements:
        if req.pause_type == "confirmation":
            if answers.decisions[req.id]:
                req.confirm()
            else:
                req.reject(answers.reasons.get(req.id))
        elif req.pause_type == "user_input":
            req.provide_user_input(answers.inputs[req.id])
        elif req.pause_type == "external_execution":
            req.set_external_execution_result(answers.results[req.id])
        elif req.pause_type == "user_feedback":
            req.provide_user_feedback(answers.picks[req.id])
