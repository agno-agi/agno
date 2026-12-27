import json
import math
from enum import Enum
from typing import Any, List, Literal, Optional, get_origin

from agno.os.interfaces.msteams.helpers import RichTextBlock, TextRun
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


def _field_type(field: UserInputField) -> Any:
    """The type the card asks for and the answer converts to, the same in a live run and a reloaded one."""
    if _is_choice(field.field_type):
        return field.field_type
    # A reload keeps only the names core knows, so a typed list such as List[int] reads as str either way
    return UserInputField.from_dict(field.to_dict()).field_type
