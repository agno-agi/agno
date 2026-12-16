"""The trigger runtime of one AgentOS: it matches deliveries against the declared triggers and starts their runs."""

import asyncio
import hashlib
import inspect
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote

from agno.db.base import AsyncBaseDb, SessionType
from agno.db.schemas.scheduler import (
    TRIGGER_EVENT_METADATA_KEY,
    TRIGGER_KEY_METADATA_KEY,
    TRIGGER_NAME_METADATA_KEY,
    TRIGGER_SOURCE_METADATA_KEY,
    build_run_endpoint,
)
from agno.db.schemas.scheduler import Schedule as StoredSchedule
from agno.triggers.source import Delivery, render_input
from agno.triggers.trigger import Events, Schedule, Trigger
from agno.utils.log import log_debug, log_info, log_warning

# managed_by of a schedule that a trigger declared.
TRIGGER_MANAGED = "trigger"
# disabled_reason of a trigger's schedule that code no longer declares.
NOT_DECLARED_REASON = "trigger_not_declared"

# How many started runs are remembered, so a redelivery in this process starts none of them again.
STARTED_LOG_SIZE = 4096

_SESSION_TYPES = {"agent": SessionType.AGENT, "team": SessionType.TEAM, "workflow": SessionType.WORKFLOW}


def _stable_id(trigger: Trigger, value: str) -> str:
    """An id made only of what code declares, so a restarted app finds what it stored before."""
    return hashlib.sha256(f"{trigger.name}\n{trigger.target_type}\n{trigger.target_id}\n{value}".encode()).hexdigest()


def session_id_for(trigger: Trigger, key: str) -> str:
    """The session every event with this key continues, for one trigger and its target."""
    return "trg_" + _stable_id(trigger, key)[:40]


async def _acall(db: Any, name: str, *args: Any, **kwargs: Any) -> Any:
    method = getattr(db, name)
    if isinstance(db, AsyncBaseDb):
        return await method(*args, **kwargs)
    return await asyncio.to_thread(method, *args, **kwargs)


async def adeclare_schedules(db: Any, triggers: Sequence[Trigger]) -> None:
    """Store the schedules the triggers declare, and turn off the ones code no longer declares.

    A declared schedule replaces a stored one of its name and keeps its stored enabled state. One
    that is no longer declared is disabled with a reason; declaring it again enables it. Only
    schedules marked as declared by a trigger are turned off. Schedules are shared by every AgentOS on
    a database, as the scheduler fires any that is due, so two apps with different ones need two databases.
    """
    from agno.scheduler import ScheduleManager

    manager = ScheduleManager(db)
    declared = set()
    for trigger in triggers:
        if not isinstance(trigger.on, Schedule):
            continue
        schedule = await _adeclare_schedule(manager, trigger)
        declared.add(trigger.name)
        if not schedule.enabled and schedule.disabled_reason == NOT_DECLARED_REASON:
            await manager.aupdate(schedule.id, enabled=True, disabled_reason=None)
    for schedule in await manager.alist_all(raise_on_error=False):
        # Only a schedule a trigger declared. What a schedule's payload says is not
        # proof of that: anyone who can write a schedule can write its payload.
        if schedule.managed_by != TRIGGER_MANAGED:
            continue
        if schedule.enabled and schedule.user_id is None and schedule.name not in declared:
            await manager.aupdate(schedule.id, enabled=False, disabled_reason=NOT_DECLARED_REASON)
            log_info(f"Schedule '{schedule.name}' is turned off: no trigger declares it any more")


async def _adeclare_schedule(manager: Any, trigger: Trigger) -> Any:
    """Store the schedule a trigger declares, and mark it as declared by a trigger."""
    assert isinstance(trigger.on, Schedule)
    cron, timezone = trigger.on.cron, trigger.on.timezone
    fields: Dict[str, Any] = {
        "endpoint": build_run_endpoint(trigger.target_type, trigger.target_id),
        "description": trigger.description,
        "payload": {"message": trigger.input},
    }

    async def stored() -> Any:
        row = await manager._acall("get_schedule_by_name", trigger.name, user_id=None)
        return StoredSchedule.from_dict(row) if isinstance(row, dict) else row

    existing = await stored()
    if existing is None:
        try:
            return await manager.acreate(
                name=trigger.name, cron=cron, timezone=timezone, provenance={"managed_by": TRIGGER_MANAGED}, **fields
            )
        except Exception:
            # Another replica stored the same schedule between this one's read and its insert, and
            # the unique name refused the second insert. The row is there now: store over it.
            existing = await stored()
            if existing is None:
                raise
    # A schedule's name is unique in a database. One that something else manages is not this
    # trigger's to write over, so the trigger is refused before anything is changed.
    if existing.managed_by != TRIGGER_MANAGED:
        raise ValueError(
            f"Trigger '{trigger.name}' cannot be stored: a schedule named '{trigger.name}' already exists on this "
            f"database and is managed by {existing.managed_by or 'nobody'}. Give this trigger another name."
        )
    if existing.cron_expr != cron or existing.timezone != timezone:
        # A new cadence has a new next run.
        fields.update(cron_expr=cron, timezone=timezone)
    # Otherwise the stored next run stands: a schedule that came due while the app was down runs
    # now, and is not pushed to its next slot by the restart.
    return await manager.aupdate(existing.id, method="POST", **fields) or existing


class TriggerRuntime:
    """Receives verified deliveries from sources and starts the runs of the triggers they concern.

    Nothing is stored here. A run is started through the AgentOS's own run route, in the background,
    so the route's checks, the queue and its idempotency key all apply. What makes a later event
    continue a conversation is the session the first run left behind.
    """

    def __init__(self, agent_os: Any, triggers: Sequence[Trigger]) -> None:
        self.agent_os = agent_os
        self.triggers: List[Trigger] = list(triggers)
        # Set by AgentOS once its app is built: runs are started through its routes.
        self.app: Any = None
        self._started: "OrderedDict[Tuple[str, str], Dict[str, Any]]" = OrderedDict()

    def kinds_of(self, source: Any) -> set:
        """Every event kind a trigger of this source starts or continues on."""
        kinds: set = set()
        for trigger in self.triggers:
            if isinstance(trigger.on, Events) and trigger.on.source is source:
                kinds.update(trigger.on.kinds)
                kinds.update(trigger.continue_on)
        return kinds

    def _component(self, trigger: Trigger) -> Any:
        listed = {
            "agent": self.agent_os.agents,
            "team": self.agent_os.teams,
            "workflow": self.agent_os.workflows,
        }[trigger.target_type]
        for component in listed or []:
            if getattr(component, "id", None) == trigger.target_id:
                return component
        return None

    async def _started_conversation(self, trigger: Trigger, session_id: str) -> bool:
        """Whether this trigger already started a run in this session."""
        db = getattr(self._component(trigger), "db", None) or self.agent_os.db
        if db is None:
            return False
        session = await _acall(
            db,
            "get_session",
            session_id=session_id,
            session_type=_SESSION_TYPES[trigger.target_type],
            deserialize=False,
        )
        return session is not None

    async def areceive(self, source: Any, delivery: Delivery) -> Dict[str, Any]:
        """Start a run for each trigger of the source that the event starts or continues.

        Returns what happened for each trigger that listens for the event's kind. Raises when a run
        could not be started, so the source asks for a redelivery; the runs that did start are
        remembered and are not started again by it.
        """
        outcomes: List[Dict[str, Any]] = []
        failures: List[str] = []
        for trigger in self.triggers:
            if not isinstance(trigger.on, Events) or trigger.on.source is not source:
                continue
            starts = delivery.kind in trigger.on.kinds
            if not starts and delivery.kind not in trigger.continue_on:
                continue
            known = self._started.get((trigger.name, delivery.delivery_id))
            if known is not None:
                outcomes.append({**known, "duplicate": True})
                continue
            try:
                outcome = await self._afire(source, trigger, delivery, starts)
            except Exception as exc:
                log_warning(f"Trigger '{trigger.name}' did not start a run for {delivery.kind}: {exc}")
                failures.append(f"{trigger.name}: {exc}")
                continue
            if outcome.get("run_id"):
                self._started[(trigger.name, delivery.delivery_id)] = outcome
                while len(self._started) > STARTED_LOG_SIZE:
                    self._started.popitem(last=False)
            else:
                log_debug(f"Trigger '{trigger.name}' ignored {delivery.kind}: {outcome.get('reason')}")
            outcomes.append(outcome)
        if failures:
            raise RuntimeError("; ".join(failures))
        return {"triggers": outcomes}

    async def _afire(self, source: Any, trigger: Trigger, delivery: Delivery, starts: bool) -> Dict[str, Any]:
        assert isinstance(trigger.on, Events)
        ignored: Dict[str, Any] = {"trigger": trigger.name, "status": "ignored"}
        reason = source.check(delivery.event, trigger.on.filters)
        if reason is not None:
            return {**ignored, "reason": reason}
        session_id = session_id_for(trigger, delivery.key) if delivery.key else None
        if not starts:
            # A continue_on event only adds a turn to a conversation this trigger started.
            if session_id is None or not await self._started_conversation(trigger, session_id):
                return {**ignored, "reason": f"this trigger has started nothing for {delivery.key or 'this event'}"}
        instruction = trigger.input if starts else trigger.continue_input
        if trigger.prepare is not None:
            if inspect.iscoroutinefunction(trigger.prepare):
                prepared = await trigger.prepare(delivery.event)
            else:
                # In a thread, so a slow one does not hold up the server's other requests.
                prepared = await asyncio.to_thread(trigger.prepare, delivery.event)
            if inspect.isawaitable(prepared):
                prepared = await prepared
            if prepared is False:
                return {**ignored, "reason": "prepare skipped the event"}
            if isinstance(prepared, str) and prepared.strip():
                instruction = prepared
        message = render_input(instruction, source.type, delivery.kind, source.describe(delivery.event))
        metadata: Dict[str, Any] = {
            **source.run_metadata(delivery.event),
            TRIGGER_NAME_METADATA_KEY: trigger.name,
            TRIGGER_SOURCE_METADATA_KEY: delivery.source_id,
            TRIGGER_EVENT_METADATA_KEY: delivery.kind,
        }
        if delivery.key:
            metadata[TRIGGER_KEY_METADATA_KEY] = delivery.key
        run = await self._astart_run(trigger, message, session_id, metadata, delivery.delivery_id)
        log_info(
            f"Trigger '{trigger.name}' started run {run['run_id']} for {delivery.kind} ({delivery.key or 'no key'})"
        )
        return {"trigger": trigger.name, "status": "started" if starts else "continued", **run}

    async def _astart_run(
        self, trigger: Trigger, message: str, session_id: Optional[str], metadata: Dict[str, Any], delivery_id: str
    ) -> Dict[str, Any]:
        """Enter the target's run route with background on; the run id and session it answers with."""
        from agno.os.utils import enter_run_route

        if self.app is None:
            raise RuntimeError("The AgentOS app is not built yet")
        form = {"message": message, "stream": "false", "background": "true"}
        if session_id is not None:
            form["session_id"] = session_id
        # The same delivery for the same trigger is the same run, also after a restart when the
        # queue is durable.
        key = "trg_" + _stable_id(trigger, delivery_id)
        response = await enter_run_route(
            self.app,
            # A trigger declared in code has no owner and fires as the system.
            None,
            "POST",
            f"/{trigger.target_type}s/{quote(trigger.target_id, safe='')}/runs",
            form=form,
            key=key,
            run_metadata=metadata,
        )
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code != 202 or not isinstance(body, dict) or not isinstance(body.get("run_id"), str):
            detail = body.get("detail") if isinstance(body, dict) else None
            raise RuntimeError(f"the run was refused ({response.status_code}): {detail or 'no detail'}")
        return {"run_id": body["run_id"], "session_id": body.get("session_id") or session_id}
