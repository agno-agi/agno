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
from agno.db.schemas.scheduler import (
    TRIGGER_EVENT_METADATA_KEY,
    TRIGGER_KEY_METADATA_KEY,
    TRIGGER_NAME_METADATA_KEY,
    TRIGGER_SOURCE_METADATA_KEY,
    build_run_endpoint,
)
from agno.db.schemas.scheduler import Schedule as StoredSchedule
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
from agno.run.base import RunStatus
from agno.triggers.source import Delivery, render_input
from agno.triggers.trigger import Events, Schedule, Trigger
from agno.utils.log import log_debug, log_info, log_warning

# managed_by of a schedule that a trigger declared.
TRIGGER_MANAGED = "trigger"
# disabled_reason of a trigger's schedule that code no longer declares.
NOT_DECLARED_REASON = "trigger_not_declared"

# How many started runs are remembered, so a redelivery in this process starts none of them again.
# Used only when the database does not store trigger events.
STARTED_LOG_SIZE = 4096

# An ignored event is kept this long: it explains why nothing ran, and is no use after that.
IGNORED_RETENTION_SECONDS = 7 * 24 * 60 * 60

# Why an event that a run made at the source itself starts nothing.
OWN_EVENT_REASON = "made by the agent's own run"
# How far a source's clock may be ahead of this one when an event's time is compared with a run's end.
# The start has no margin: a person's second quick reply comes just before the run of the first one.
CLOCK_MARGIN_SECONDS = 2
# A run left unfinished by a crash keeps its status. It counts as going for this long and no longer, so
# it does not stop replies for good.
UNFINISHED_RUN_SECONDS = 60 * 60
# How many of a conversation's newest runs are looked at to tell whether one was going.
RECENT_RUNS = 100


def stores_trigger_events(db: Any) -> bool:
    """Whether a database stores trigger events: the PostgreSQL and SQLite adapters do."""
    if db is None:
        return False
    base = AsyncBaseDb if isinstance(db, AsyncBaseDb) else BaseDb
    create = getattr(type(db), "create_trigger_event", None)
    return create is not None and create is not base.create_trigger_event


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


def _outcome_of(stored: Dict[str, Any]) -> Dict[str, Any]:
    """A recorded event as the outcome a delivery is answered with."""
    outcome: Dict[str, Any] = {"trigger": stored["trigger_name"], "status": stored["status"], "event_id": stored["id"]}
    for name in ("reason", "run_id", "session_id"):
        if stored.get(name):
            outcome[name] = stored[name]
    return outcome


def _was_going(run: Dict[str, Any], when: float) -> bool:
    """Whether a stored run was going at a time, in epoch seconds."""
    started = run.get("created_at")
    if started is None:
        return False
    ended = run.get("updated_at")
    if ended is None:
        # An adapter that keeps no update time: the run says how long it took.
        ended = started + (((run.get("run_data") or run).get("metrics") or {}).get("duration") or 0)
    if run.get("status") in (RunStatus.pending, RunStatus.running):
        ended += UNFINISHED_RUN_SECONDS
    return started <= when <= ended + CLOCK_MARGIN_SECONDS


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

    async def _ran_at(self, source: Any, key: str, when: float) -> bool:
        """Whether a run that this source's triggers started for this key was going at that time.

        Every trigger of the source is asked about, not only the one the event is for: two triggers
        that continue on the same issue would otherwise answer each other.
        """
        for trigger in self.triggers:
            if not isinstance(trigger.on, Events) or trigger.on.source is not source:
                continue
            db = getattr(self._component(trigger), "db", None) or self.agent_os.db
            if db is None:
                continue
            rows, _ = await _acall(
                db,
                "get_runs",
                session_id=session_id_for(trigger, key),
                sort_by="created_at",
                sort_order="desc",
                limit=RECENT_RUNS,
                deserialize=False,
            )
            if any(_was_going(row, when) for row in rows):
                return True
        return False

    async def _made_by_a_run(self, source: Any, delivery: Delivery) -> bool:
        """Whether the event is something a run did at the source, such as the comment it posted."""
        when = source.made_at(delivery.event)
        if when is None or delivery.key is None:
            return False
        return await self._ran_at(source, delivery.key, when) and await source.amade_by_agent_account(delivery.event)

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
            refused = exc
        found, _ = await _acall(
            self.db,
            "get_trigger_events",
            trigger_name=trigger.name,
            delivery_id=delivery.delivery_id,
            limit=1,
        )
        if not found:
            # The insert was refused for another reason, e.g. a table with other columns.
            raise refused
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
        listening = [
            trigger
            for trigger in self.triggers
            if isinstance(trigger.on, Events)
            and trigger.on.source is source
            and (delivery.kind in trigger.on.kinds or delivery.kind in trigger.continue_on)
        ]
        own = any(trigger.ignore_own_events for trigger in listening) and await self._made_by_a_run(source, delivery)
        for trigger in listening:
            if own and trigger.ignore_own_events:
                # Not recorded: the agent's every reply would add an event that nobody sent.
                log_debug(f"Trigger '{trigger.name}' skipped {delivery.kind} on {delivery.key}: a run made it")
                outcomes.append({"trigger": trigger.name, "status": EVENT_IGNORED, "reason": OWN_EVENT_REASON})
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
            LookupError: No such event.
            ValueError: The event cannot be run again: its trigger is no longer declared, or it was
                ignored and its content was not kept.
        """
        if not self.records:
            raise ValueError("This database does not store trigger events, so there is nothing to replay")
        stored = await _acall(self.db, "get_trigger_event", event_id)
        if stored is None:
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
