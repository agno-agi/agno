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
from agno.triggers.trigger import Events, Trigger


def _trigger(trigger: Trigger) -> TriggerResponse:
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
            **common, source_id=on.source_id, events=list(on.kinds), continue_on=trigger.continue_on, filters=on.filters
        )
    return TriggerResponse(**common, cron=on.cron, timezone=on.timezone)


def get_triggers_router(agent_os: Any, settings: Any) -> APIRouter:
    """The router for the triggers of one AgentOS. Events are read from its database."""
    from agno.os.auth import get_authentication_dependency

    router = APIRouter(tags=["Triggers"])
    auth_dependency = get_authentication_dependency(settings)

    def runtime() -> Any:
        return agent_os._trigger_runtime

    async def db_call(method: str, *args: Any, **kwargs: Any) -> Any:
        active = runtime()
        if active is None or not active.records:
            raise HTTPException(503, "This AgentOS's database does not store trigger events")
        fn = getattr(active.db, method)
        if isinstance(active.db, AsyncBaseDb):
            return await fn(*args, **kwargs)
        return await asyncio.to_thread(fn, *args, **kwargs)

    @router.get(
        "/triggers",
        response_model=List[TriggerResponse],
        operation_id="list_triggers",
        dependencies=[Depends(auth_dependency)],
    )
    async def list_triggers() -> List[TriggerResponse]:
        """The triggers declared on this AgentOS."""
        return [_trigger(trigger) for trigger in agent_os.triggers]

    @router.get(
        "/triggers/events",
        response_model=PaginatedResponse[TriggerEventResponse],
        operation_id="list_trigger_events",
        dependencies=[Depends(auth_dependency)],
    )
    async def list_trigger_events(
        trigger_name: Optional[str] = Query(None, description="Only events of this trigger"),
        status: Optional[str] = Query(None, description="pending, started, continued, ignored or failed"),
        event_key: Optional[str] = Query(None, description="Only events of one conversation, e.g. owner/name#12"),
        limit: int = Query(20, ge=1, le=100),
        page: int = Query(1, ge=1),
    ) -> PaginatedResponse[TriggerEventResponse]:
        """What each trigger did with each event it was asked about, newest first."""
        if status is not None and status not in EVENT_STATUSES:
            raise HTTPException(422, f"status must be one of {list(EVENT_STATUSES)}")
        started = time.time()
        rows, total = await db_call(
            "get_trigger_events",
            os_id=runtime().os_id,
            trigger_name=trigger_name,
            status=status,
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
        row = await db_call("get_trigger_event", event_id)
        if row is None or row["os_id"] != runtime().os_id:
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
        active = runtime()
        if active is None or not active.records:
            raise HTTPException(503, "This AgentOS's database does not store trigger events")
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
