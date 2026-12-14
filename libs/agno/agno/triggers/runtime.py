"""The trigger runtime of one AgentOS: it matches deliveries against the declared triggers and starts their runs."""

import asyncio
import hashlib
import inspect
import time
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote
from uuid import uuid4

from agno.db.base import AsyncBaseDb, BaseDb, SessionType
from agno.db.schemas.scheduler import Schedule as StoredSchedule
from agno.db.schemas.scheduler import build_run_endpoint
from agno.db.schemas.triggers import (
    EVENT_CONTINUED,
    EVENT_FAILED,
    EVENT_IGNORED,
    EVENT_PENDING,
    EVENT_STARTED,
    HANDLED_STATUSES,
    TriggerEvent,
    new_trigger_event_id,
)
from agno.db.utils import is_unique_violation
from agno.triggers.source import Delivery, render_input
from agno.triggers.trigger import Events, Schedule, Trigger
from agno.utils.log import log_debug, log_info, log_warning

# Run metadata keys that say which trigger and event started a run.
TRIGGER_NAME_METADATA_KEY = "trigger_name"
TRIGGER_SOURCE_METADATA_KEY = "trigger_source"
TRIGGER_EVENT_METADATA_KEY = "trigger_event"
TRIGGER_KEY_METADATA_KEY = "trigger_key"

# managed_by of a schedule that a trigger declared, followed by the AgentOS that declared it.
TRIGGER_MANAGED = "trigger"
# disabled_reason of a trigger's schedule that code no longer declares.
NOT_DECLARED_REASON = "trigger_not_declared"

# How many started runs are remembered, so a redelivery in this process starts none of them again.
# Used only when the database does not store trigger events.
STARTED_LOG_SIZE = 4096

# An ignored event is kept this long: it explains why nothing ran, and is no use after that.
IGNORED_RETENTION_SECONDS = 7 * 24 * 60 * 60


def stores_trigger_events(db: Any) -> bool:
    """Whether a database stores trigger events: the PostgreSQL and SQLite adapters do."""
    if db is None:
        return False
    base = AsyncBaseDb if isinstance(db, AsyncBaseDb) else BaseDb
    create = getattr(type(db), "create_trigger_event", None)
    return create is not None and create is not base.create_trigger_event


_SESSION_TYPES = {"agent": SessionType.AGENT, "team": SessionType.TEAM, "workflow": SessionType.WORKFLOW}


def schedule_manager_of(os_id: str) -> str:
    """managed_by of the schedules the triggers of one AgentOS declare.

    The schedules table has no column for an AgentOS, so the id rides in the provenance field.
    """
    return f"{TRIGGER_MANAGED}:{os_id}"


def session_id_for(os_id: str, trigger_name: str, key: str) -> str:
    """The session every event with this key continues, for one trigger of one AgentOS."""
    return "trg_" + hashlib.sha256(f"{os_id}\n{trigger_name}\n{key}".encode()).hexdigest()[:40]


async def _acall(db: Any, name: str, *args: Any, **kwargs: Any) -> Any:
    method = getattr(db, name)
    if isinstance(db, AsyncBaseDb):
        return await method(*args, **kwargs)
    return await asyncio.to_thread(method, *args, **kwargs)


async def adeclare_schedules(db: Any, triggers: Sequence[Trigger], os_id: str) -> None:
    """Store the schedules the triggers declare, and turn off the ones code no longer declares.

    A declared schedule replaces a stored one of its name and keeps its stored enabled state. One
    that is no longer declared is disabled with a reason; declaring it again enables it. Only
    schedules marked as declared by this AgentOS's triggers are turned off.
    """
    from agno.scheduler import ScheduleManager

    manager = ScheduleManager(db)
    owner = schedule_manager_of(os_id)
    declared = set()
    for trigger in triggers:
        if not isinstance(trigger.on, Schedule):
            continue
        schedule = await _adeclare_schedule(manager, trigger, owner)
        declared.add(trigger.name)
        if not schedule.enabled and schedule.disabled_reason == NOT_DECLARED_REASON:
            await manager.aupdate(schedule.id, enabled=True, disabled_reason=None)
    for schedule in await manager.alist_all(raise_on_error=False):
        # Only a schedule this AgentOS's triggers declared. What a schedule's payload says is not
        # proof of that: anyone who can write a schedule can write its payload.
        if schedule.managed_by != owner:
            continue
        if schedule.enabled and schedule.user_id is None and schedule.name not in declared:
            await manager.aupdate(schedule.id, enabled=False, disabled_reason=NOT_DECLARED_REASON)


async def _adeclare_schedule(manager: Any, trigger: Trigger, owner: str) -> Any:
    """Store the schedule a trigger declares, and mark it as declared by this AgentOS's triggers."""
    assert isinstance(trigger.on, Schedule)
    cron, timezone = trigger.on.cron, trigger.on.timezone
    fields: Dict[str, Any] = {
        "endpoint": build_run_endpoint(trigger.target_type, trigger.target_id),
        "description": trigger.description,
        "payload": {"message": trigger.input, "metadata": {TRIGGER_NAME_METADATA_KEY: trigger.name}},
    }

    async def stored() -> Any:
        row = await manager._acall("get_schedule_by_name", trigger.name, user_id=None)
        return StoredSchedule.from_dict(row) if isinstance(row, dict) else row

    existing = await stored()
    if existing is None:
        try:
            return await manager.acreate(
                name=trigger.name, cron=cron, timezone=timezone, provenance={"managed_by": owner}, **fields
            )
        except Exception:
            # Another replica stored the same schedule between this one's read and its insert, and
            # the unique name refused the second insert. The row is there now: store over it.
            existing = await stored()
            if existing is None:
                raise
    # A schedule's name is unique in a database. One that something else manages is not this
    # trigger's to write over, so the trigger is refused before anything is changed.
    if existing.managed_by != owner:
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


def _outcome_of(stored: Dict[str, Any]) -> Dict[str, Any]:
    """A recorded event as the outcome a delivery is answered with."""
    outcome: Dict[str, Any] = {"trigger": stored["trigger_name"], "status": stored["status"], "event_id": stored["id"]}
    for name in ("reason", "run_id", "session_id"):
        if stored.get(name):
            outcome[name] = stored[name]
    return outcome


class TriggerRuntime:
    """Receives verified deliveries from sources and starts the runs of the triggers they concern.

    A run is started through the AgentOS's own run route, in the background, so the route's checks,
    the queue and its idempotency key all apply. Each event a trigger is asked about is recorded:
    what arrived, what the trigger did, and the run it started. The record is what makes a
    redelivery start nothing after a restart, and what an event is replayed from. On a database that
    does not store trigger events, the runtime works without the record and a redelivery is only
    recognized within this process.
    """

    def __init__(self, agent_os: Any, triggers: Sequence[Trigger]) -> None:
        self.agent_os = agent_os
        self.os_id: str = str(agent_os.id)
        self.triggers: List[Trigger] = list(triggers)
        self.db: Any = agent_os.db
        self.records: bool = stores_trigger_events(self.db)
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

    def trigger_named(self, name: str) -> Optional[Trigger]:
        return next((trigger for trigger in self.triggers if trigger.name == name), None)

    async def aprune(self) -> int:
        """Delete the ignored events that are older than the retention. Returns how many."""
        if not self.records:
            return 0
        before = int(time.time()) - IGNORED_RETENTION_SECONDS
        try:
            return int(await _acall(self.db, "delete_trigger_events", before, status=EVENT_IGNORED))
        except Exception as exc:
            log_warning(f"Old trigger events could not be deleted: {exc}")
            return 0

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

    async def _arecord(
        self, source: Any, trigger: Trigger, delivery: Delivery, replay_of: Optional[str] = None
    ) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
        """Record the event for the trigger before anything runs.

        Returns the id of the row to finish, and the earlier outcome when this trigger already
        handled the delivery. An earlier attempt that never finished, or that failed, is taken up
        again in its own row.
        """
        if not self.records:
            return None, self._started.get((trigger.name, delivery.delivery_id))
        row = TriggerEvent(
            id=new_trigger_event_id(),
            os_id=self.os_id,
            trigger_name=trigger.name,
            source_id=delivery.source_id,
            delivery_id=delivery.delivery_id,
            kind=delivery.kind,
            status=EVENT_PENDING,
            event_key=delivery.key,
            target_type=trigger.target_type,
            target_id=trigger.target_id,
            event=source.dump(delivery.event),
            replay_of=replay_of,
        ).to_dict()
        try:
            await _acall(self.db, "create_trigger_event", row)
            return row["id"], None
        except Exception as exc:
            if not is_unique_violation(exc):
                raise
        found, _ = await _acall(
            self.db,
            "get_trigger_events",
            os_id=self.os_id,
            trigger_name=trigger.name,
            delivery_id=delivery.delivery_id,
            limit=1,
        )
        earlier = found[0]
        if earlier["status"] in HANDLED_STATUSES:
            return earlier["id"], _outcome_of(earlier)
        return earlier["id"], None

    async def _afinish(
        self, event_id: Optional[str], trigger: Trigger, delivery: Delivery, outcome: Dict[str, Any]
    ) -> None:
        """Write what the trigger did with the event."""
        if event_id is None:
            if outcome.get("run_id"):
                self._started[(trigger.name, delivery.delivery_id)] = outcome
                while len(self._started) > STARTED_LOG_SIZE:
                    self._started.popitem(last=False)
            return
        fields: Dict[str, Any] = {"status": outcome["status"], "reason": outcome.get("reason")}
        if outcome.get("run_id"):
            fields.update(run_id=outcome["run_id"], session_id=outcome.get("session_id"))
        if outcome["status"] == EVENT_IGNORED:
            # An event that starts nothing only has to explain why: what its sender wrote is not kept.
            fields["event"] = None
        try:
            await _acall(self.db, "update_trigger_event", event_id, **fields)
        except Exception as exc:
            # The run is what matters and it stands. The row stays pending and is taken up again
            # by a redelivery, where the run route's idempotency key answers with the same run.
            log_warning(f"Trigger event {event_id} could not be updated: {exc}")

    async def _ahandle(
        self, source: Any, trigger: Trigger, delivery: Delivery, replay_of: Optional[str] = None
    ) -> Dict[str, Any]:
        """Record the event for one trigger, fire it, and record what happened. Raises when the run could not start."""
        starts = delivery.kind in trigger.on.kinds  # type: ignore[union-attr]
        event_id, earlier = await self._arecord(source, trigger, delivery, replay_of)
        if earlier is not None:
            return {**earlier, "duplicate": True}
        try:
            outcome = await self._afire(source, trigger, delivery, starts)
        except Exception as exc:
            await self._afinish(
                event_id, trigger, delivery, {"trigger": trigger.name, "status": EVENT_FAILED, "reason": str(exc)}
            )
            raise
        if event_id is not None:
            outcome["event_id"] = event_id
        await self._afinish(event_id, trigger, delivery, outcome)
        if not outcome.get("run_id"):
            log_debug(f"Trigger '{trigger.name}' ignored {delivery.kind}: {outcome.get('reason')}")
        return outcome

    async def areceive(self, source: Any, delivery: Delivery) -> Dict[str, Any]:
        """Start a run for each trigger of the source that the event starts or continues.

        Returns what happened for each trigger that listens for the event's kind. Raises when a run
        could not be started, so the source asks for a redelivery; the runs that did start are
        recorded and are not started again by it.
        """
        outcomes: List[Dict[str, Any]] = []
        failures: List[str] = []
        for trigger in self.triggers:
            if not isinstance(trigger.on, Events) or trigger.on.source is not source:
                continue
            if delivery.kind not in trigger.on.kinds and delivery.kind not in trigger.continue_on:
                continue
            try:
                outcomes.append(await self._ahandle(source, trigger, delivery))
            except Exception as exc:
                log_warning(f"Trigger '{trigger.name}' did not start a run for {delivery.kind}: {exc}")
                failures.append(f"{trigger.name}: {exc}")
        if failures:
            raise RuntimeError("; ".join(failures))
        return {"triggers": outcomes}

    async def areplay(self, event_id: str) -> Dict[str, Any]:
        """Run a recorded event again, as a new event that names the one it replays.

        Raises:
            LookupError: No such event for this AgentOS.
            ValueError: The event cannot be run again: its trigger is no longer declared, or it was
                ignored and its content was not kept.
        """
        if not self.records:
            raise ValueError("This database does not store trigger events, so there is nothing to replay")
        stored = await _acall(self.db, "get_trigger_event", event_id)
        if stored is None or stored["os_id"] != self.os_id:
            raise LookupError(f"Trigger event {event_id} not found")
        trigger = self.trigger_named(stored["trigger_name"])
        if trigger is None or not isinstance(trigger.on, Events):
            raise ValueError(f"Trigger '{stored['trigger_name']}' is no longer declared")
        if not stored.get("event"):
            raise ValueError("The event was ignored and its content was not kept; redeliver it from its source")
        source = trigger.on.source
        delivery = Delivery(
            source_id=stored["source_id"],
            delivery_id=f"{stored['delivery_id']}#replay-{uuid4().hex[:8]}",
            kind=stored["kind"],
            key=stored.get("event_key"),
            event=source.load(stored["event"]),
        )
        return await self._ahandle(source, trigger, delivery, replay_of=event_id)

    async def _afire(self, source: Any, trigger: Trigger, delivery: Delivery, starts: bool) -> Dict[str, Any]:
        assert isinstance(trigger.on, Events)
        ignored: Dict[str, Any] = {"trigger": trigger.name, "status": EVENT_IGNORED}
        reason = source.check(delivery.event, trigger.on.filters)
        if reason is not None:
            return {**ignored, "reason": reason}
        session_id = session_id_for(self.os_id, trigger.name, delivery.key) if delivery.key else None
        if not starts:
            # A continue_on event only adds a turn to a conversation this trigger started.
            if session_id is None or not await self._started_conversation(trigger, session_id):
                return {**ignored, "reason": f"this trigger has started nothing for {delivery.key or 'this event'}"}
        instruction = trigger.input
        if trigger.prepare is not None:
            prepared = trigger.prepare(delivery.event)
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
        return {"trigger": trigger.name, "status": EVENT_STARTED if starts else EVENT_CONTINUED, **run}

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
        key = "trg_" + hashlib.sha256(f"{self.os_id}\n{trigger.name}\n{delivery_id}".encode()).hexdigest()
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
