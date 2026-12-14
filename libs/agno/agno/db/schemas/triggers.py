"""The record of one event a trigger was asked about: what arrived, what the trigger did, and the run it started."""

import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional
from uuid import uuid4

# The trigger has the event and has not answered yet. A row left here is an event that was lost
# mid-way, e.g. by a restart: a redelivery or a replay takes it up again.
EVENT_PENDING = "pending"
# The event started a run, or added a turn to a conversation the trigger had started.
EVENT_STARTED = "started"
EVENT_CONTINUED = "continued"
# The trigger listens for the kind and did not take this event; ``reason`` says why.
EVENT_IGNORED = "ignored"
# The run could not be started; ``reason`` says why.
EVENT_FAILED = "failed"

EVENT_STATUSES = (EVENT_PENDING, EVENT_STARTED, EVENT_CONTINUED, EVENT_IGNORED, EVENT_FAILED)
# Statuses of an event whose run exists: a redelivery of it starts nothing.
HANDLED_STATUSES = (EVENT_STARTED, EVENT_CONTINUED, EVENT_IGNORED)


def new_trigger_event_id() -> str:
    return f"tev_{uuid4().hex}"


@dataclass
class TriggerEvent:
    """One event for one trigger. A delivery that two triggers listen for is two rows."""

    id: str
    # The AgentOS whose trigger this is. Names are unique within one.
    os_id: str
    trigger_name: str
    source_id: str
    # The source's id for the delivery. With os_id and trigger_name it is unique: the same
    # delivery reaches a trigger once.
    delivery_id: str
    kind: str
    status: str
    # What groups events into one conversation, e.g. "owner/name#12".
    event_key: Optional[str] = None
    reason: Optional[str] = None
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    run_id: Optional[str] = None
    session_id: Optional[str] = None
    # The event as its source stored it: enough to run it again. Left out for an ignored event.
    event: Optional[Dict[str, Any]] = None
    # The event this one replays.
    replay_of: Optional[str] = None
    created_at: Optional[int] = None
    updated_at: Optional[int] = None

    def __post_init__(self) -> None:
        if self.created_at is None:
            self.created_at = int(time.time())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
