from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class TriggerResponse(BaseModel):
    """A trigger declared on this AgentOS."""

    name: str
    description: Optional[str] = None
    target_type: str = Field(..., description="agent, team or workflow")
    target_id: str
    input: str
    source_id: Optional[str] = Field(None, description="The interface the events come from; none for a schedule")
    source_type: str = Field(..., description="github, slack or schedule")
    events: List[str] = Field(default_factory=list, description="Event kinds that start a run")
    continue_on: List[str] = Field(default_factory=list, description="Event kinds that continue a started conversation")
    continue_input: Optional[str] = Field(None, description="The instruction for a continue_on event")
    filters: Dict[str, Any] = Field(default_factory=dict)
    cron: Optional[str] = Field(None, description="Set for a schedule trigger")
    timezone: Optional[str] = None
    schedule_id: Optional[str] = Field(None, description="The stored schedule of a schedule trigger")


class TriggerEventResponse(BaseModel):
    """What one trigger did with one event."""

    id: str
    trigger_name: str
    source_id: str
    delivery_id: str
    kind: str
    status: str = Field(..., description="pending, started, continued, ignored or failed")
    reason: Optional[str] = None
    event_key: Optional[str] = Field(None, description="What groups events into one conversation")
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    run_id: Optional[str] = None
    session_id: Optional[str] = None
    replay_of: Optional[str] = None
    created_at: Optional[int] = None
    updated_at: Optional[int] = None


class TriggerEventDetailResponse(TriggerEventResponse):
    event: Optional[Dict[str, Any]] = Field(None, description="The stored event; not kept for an ignored one")


class TriggerReplayResponse(BaseModel):
    """What the trigger did with the replayed event."""

    trigger: str
    status: str
    event_id: Optional[str] = None
    reason: Optional[str] = None
    run_id: Optional[str] = None
    session_id: Optional[str] = None
