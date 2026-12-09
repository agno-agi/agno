from dataclasses import dataclass, field
from typing import Optional, Set


@dataclass
class StreamState:
    """Per-response lifecycle state for AI SDK UI message parts."""

    message_id: Optional[str] = None
    started: bool = False
    finished: bool = False
    text_id: Optional[str] = None
    reasoning_id: Optional[str] = None
    reasoning_step_count: int = 0
    step_open: bool = False
    tool_call_ids: Set[str] = field(default_factory=set)
    ended_tool_call_ids: Set[str] = field(default_factory=set)
