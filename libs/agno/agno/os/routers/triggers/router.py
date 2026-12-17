"""Trigger API router: the declared triggers, the events they were asked about, and replay."""

import asyncio
import math
import time
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from agno.db.base import AsyncBaseDb
from agno.db.schemas.triggers import EVENT_STATUSES
from agno.os.routers.triggers.schema import (
    TriggerEventDetailResponse,
    TriggerEventResponse,
    TriggerReplayResponse,
    TriggerResponse,
)
from agno.os.schema import PaginatedResponse, PaginationInfo
from agno.triggers.runtime import TRIGGER_MANAGED, stores_trigger_events
from agno.triggers.trigger import Events, Trigger
from agno.utils.log import log_warning


def _trigger(trigger: Trigger, schedule_id: Optional[str] = None) -> TriggerResponse:
    on = trigger.on
    common = dict(
        name=trigger.name,
        description=trigger.description,
        target_type=trigger.target_type,
        target_id=trigger.target_id,
        input=trigger.input,
    )
    if isinstance(on, Events):
        return TriggerResponse(
            **common,
            source_id=on.source_id,
            source_type=on.source.type,
            events=list(on.kinds),
            continue_on=trigger.continue_on,
            continue_input=trigger.continue_input if trigger.continue_on else None,
            filters=on.filters,
        )
    return TriggerResponse(
        **common, source_type="schedule", cron=on.cron, timezone=on.timezone, schedule_id=schedule_id
    )


def get_triggers_router(agent_os: Any, settings: Any) -> APIRouter:
    """The router for the triggers of one AgentOS. Events are read from its database.

    It is served without any trigger declared too: the list is empty, and the events that
    triggers recorded before they were removed from the code can still be read.
    """
    from agno.os.auth import get_authentication_dependency

    router = APIRouter(tags=["Triggers"])
    auth_dependency = get_authentication_dependency(settings)

    async def db_call(method: str, *args: Any, **kwargs: Any) -> Any:
        fn = getattr(agent_os.db, method)
        if isinstance(agent_os.db, AsyncBaseDb):
            return await fn(*args, **kwargs)
        return await asyncio.to_thread(fn, *args, **kwargs)

    def require_records() -> None:
        if not stores_trigger_events(agent_os.db):
            raise HTTPException(503, "This AgentOS's database does not store trigger events")

    async def schedule_id_of(trigger: Trigger) -> Optional[str]:
        """The schedule a trigger declared. Without one the trigger is still listed."""
        try:
            row = await db_call("get_schedule_by_name", trigger.name)
        except Exception as exc:
            log_warning(f"The schedule of trigger '{trigger.name}' could not be read: {exc}")
            return None
        schedule = row if isinstance(row, dict) or row is None else row.to_dict()
        if schedule is None or schedule.get("managed_by") != TRIGGER_MANAGED:
            return None
        return schedule["id"]

    @router.get(
        "/triggers",
        response_model=List[TriggerResponse],
        operation_id="list_triggers",
        dependencies=[Depends(auth_dependency)],
    )
    async def list_triggers() -> List[TriggerResponse]:
        """The triggers declared on this AgentOS."""
        return [
            _trigger(trigger, await schedule_id_of(trigger) if trigger.is_schedule else None)
            for trigger in agent_os.triggers
        ]

    @router.get(
        "/triggers/events",
        response_model=PaginatedResponse[TriggerEventResponse],
        operation_id="list_trigger_events",
        dependencies=[Depends(auth_dependency)],
    )
    async def list_trigger_events(
        trigger_name: Optional[str] = Query(None, description="Only events of this trigger"),
        status: Optional[List[str]] = Query(
            None, description="pending, started, continued, ignored or failed. Repeat it to match any of several"
        ),
        event_key: Optional[str] = Query(None, description="Only events of one conversation, e.g. owner/name#12"),
        limit: int = Query(20, ge=1, le=100),
        page: int = Query(1, ge=1),
    ) -> PaginatedResponse[TriggerEventResponse]:
        """What each trigger did with each event it was asked about, newest first."""
        require_records()
        if set(status or ()) - set(EVENT_STATUSES):
            raise HTTPException(422, f"status must be one of {list(EVENT_STATUSES)}")
        started = time.time()
        rows, total = await db_call(
            "get_trigger_events",
            trigger_name=trigger_name,
            status=status or None,
            event_key=event_key,
            limit=limit,
            page=page,
        )
        return PaginatedResponse(
            data=[TriggerEventResponse(**row) for row in rows],
            meta=PaginationInfo(
                page=page,
                limit=limit,
                total_pages=math.ceil(total / limit) if total else 0,
                total_count=total,
                search_time_ms=round((time.time() - started) * 1000, 2),
            ),
        )

    @router.get(
        "/triggers/events/{event_id}",
        response_model=TriggerEventDetailResponse,
        operation_id="get_trigger_event",
        dependencies=[Depends(auth_dependency)],
    )
    async def get_trigger_event(event_id: str) -> TriggerEventDetailResponse:
        """One event, with what its source stored for it."""
        require_records()
        row = await db_call("get_trigger_event", event_id)
        if row is None:
            raise HTTPException(404, "Trigger event not found")
        return TriggerEventDetailResponse(**row)

    @router.post(
        "/triggers/events/{event_id}/replay",
        response_model=TriggerReplayResponse,
        status_code=202,
        operation_id="replay_trigger_event",
        dependencies=[Depends(auth_dependency)],
    )
    async def replay_trigger_event(event_id: str) -> TriggerReplayResponse:
        """Run a recorded event again. The replay is a new event that names the one it replays."""
        require_records()
        active = agent_os._trigger_runtime
        if active is None:
            raise HTTPException(409, "This AgentOS declares no triggers")
        try:
            outcome = await active.areplay(event_id)
        except LookupError:
            raise HTTPException(404, "Trigger event not found")
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        except Exception as exc:
            raise HTTPException(502, f"The run could not be started: {exc}")
        return TriggerReplayResponse(**outcome)

    return router
