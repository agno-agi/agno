"""Super Agent's proactive check: offer the company's waiting work in Slack, one decision per post.

- _missing and _aresolve_destination say where offers go, or what stops them.
- _ensure_proactive_schedule keeps one built-in schedule in step with OSManager(proactive=...).
- _adecisions lists what waits on a person under every active Goal, each with the one action offered.
- _run_proactive_check is what the schedule runs. Decisions with no receipt go together to one read-only
  run of Super Agent, which raises at most one. Nothing without a receipt means no model run.
- _Offers keeps a receipt per decision: asked, or passed over. A decision is asked once, and a reply in
  the thread is given its offer.
"""

import asyncio
import json
import os
import re
import time
from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote
from uuid import uuid4

from agno.db.schemas.scheduler import PROACTIVE_CHECK_METADATA_KEY, PROACTIVE_SCHEDULE_ID
from agno.os.manager.config import Proactive
from agno.utils.log import log_warning

# The first words of every check's input, which tell the model and a reader that no person wrote it.
PROACTIVE_LABEL = "Proactive check from AgentOS"

# Where OSManager(proactive=True) reads its Slack channel.
CHANNEL_ENV = "AGENTOS_PROACTIVE_CHANNEL"

# The Slack message metadata that marks a post as one offer.
OFFER_EVENT = "agno_proactive_offer"

# Why the built-in schedule is switched off when the setting is removed or incomplete.
_OFF_REASON = "proactive_off"

_NAMESPACE = "company/proactive"
_OFFERS_PATH = "offers.json"
_LOCK_PATH = "check-lock.json"
# Seconds one check holds the offers.
_LEASE_SECONDS = 900
# Decisions one model run is shown, the rest wait for the next check; and offers it is told were made.
_SHOWN = 25
_ASKED_SHOWN = 30
# Seconds a receipt is kept after its item stopped waiting, so a late reply still finds its offer.
_KEPT_SECONDS = 90 * 24 * 60 * 60
# Seconds before a receipt left at "sending" is looked for in the channel.
_SETTLE_SECONDS = 60

# Seconds a check's model run may take.
_CHECK_SECONDS = 600

# Slack's limit for a message sent as markdown, and seconds one Slack call may take.
_MARKDOWN_LIMIT = 12000
_SLACK_SECONDS = 30
_CHANNEL_ID = re.compile(r"^[CGD][A-Z0-9]{6,}$")
_CHANNEL_PAGES = 20
_LISTED = 500

# What a reply does, per kind of waiting item.
_ACTIONS: Dict[str, Dict[str, str]] = {
    "proposed": {
        "name": "accept_and_start",
        "label": "Start it",
        "reply": "Reply in this thread: {mention} **start it**",
        "effect": "accepts the proposed Task and starts the work",
    },
    "in_review": {
        "name": "complete",
        "label": "Complete it",
        "reply": "Reply in this thread: {mention} **complete it**",
        "effect": "marks the reviewed Task as done",
    },
    "failed": {
        "name": "retry",
        "label": "Retry it",
        "reply": "Reply in this thread: {mention} **retry it**",
        "effect": "starts the failed Task again",
    },
    "needs_input": {
        "name": "answer_and_retry",
        "label": "Answer and retry",
        "reply": "Reply in this thread with {mention} and your answer.",
        "effect": "gives the answer to a new attempt of the Task",
    },
    "project_proposed": {
        "name": "approve",
        "label": "Approve it",
        "reply": "Reply in this thread: {mention} **approve it**",
        "effect": "approves the proposed Project",
    },
}
_WAITS = {
    "proposed": "it is proposed and waits for someone to accept it",
    "in_review": "its work is finished and waits for review",
    "failed": "its last run failed",
    "needs_input": "its run asked a person a question",
    "project_proposed": "it is proposed and waits for approval",
}

# What one check answers: the one item to raise, its message, and items that deserve their own post later.
_CHOICE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "item": {"type": ["integer", "null"]},
        "message": {"type": ["string", "null"]},
        "later": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["item", "message", "later"],
    "additionalProperties": False,
}


def _setting(agent_os: Any) -> Optional[Proactive]:
    manager = getattr(agent_os, "_manager", None)
    setting = manager.config.proactive if manager is not None else None
    return setting if isinstance(setting, Proactive) else None


def _channel(config: Proactive) -> Optional[str]:
    """The configured channel: the setting's own, else the environment's."""
    return config.channel or (os.getenv(CHANNEL_ENV) or "").strip() or None


def _slack_interfaces(agent_os: Any, config: Proactive) -> List[Any]:
    """The Slack interfaces a check may post through: those that serve Super Agent, so thread replies reach it."""
    team = agent_os.manager
    serving = [
        interface
        for interface in agent_os.interfaces or []
        if getattr(interface, "type", None) == "slack" and team is not None and getattr(interface, "team", None) is team
    ]
    if config.interface:
        wanted = config.interface.strip("/")
        serving = [interface for interface in serving if str(getattr(interface, "prefix", "")).strip("/") == wanted]
    return serving


def _missing(agent_os: Any) -> Optional[str]:
    """What a turned-on proactive check still lacks, in words a person can act on, or None."""
    config = _setting(agent_os)
    if config is None:
        return None
    if not agent_os._scheduler_enabled:
        return "the scheduler is off. Set AgentOS(scheduler=True)."
    if agent_os._company_db is None:
        return "Company is off. Set AgentOS(company=...)."
    if not _channel(config):
        return f"no Slack channel is set. Set {CHANNEL_ENV} or Proactive(channel=...)."
    serving = _slack_interfaces(agent_os, config)
    if not serving and config.interface:
        return f"no Slack interface with prefix {config.interface} serves Super Agent."
    if not serving:
        return "no Slack interface serves Super Agent. Attach Slack(team=agent_os.manager)."
    if len(serving) > 1:
        prefixes = ", ".join(sorted(str(getattr(interface, "prefix", "")) for interface in serving))
        return f"several Slack interfaces serve Super Agent ({prefixes}). Name one with Proactive(interface=...)."
    return None


@dataclass
class _Destination:
    """Where offers are posted, as Slack resolved it, or the problem that stops them."""

    channel: Optional[str] = None
    channel_id: Optional[str] = None
    channel_name: Optional[str] = None
    bot_user_id: Optional[str] = None
    interface: Any = None
    problem: Optional[str] = None

    @property
    def label(self) -> str:
        name = f"#{self.channel_name}" if self.channel_name else str(self.channel)
        return f"{name} ({self.channel_id})" if self.channel_id and self.channel_id != name else name


async def _afind_channel(client: Any, name: str) -> Optional[Dict[str, Any]]:
    """The channel with this name among those the bot can see, or None."""
    from agno.os.interfaces.slack.helpers import slack_error_code

    wanted = name.lstrip("#").lower()
    kinds = "public_channel,private_channel"
    cursor: Optional[str] = None
    for _ in range(_CHANNEL_PAGES):
        kwargs: Dict[str, Any] = {"types": kinds, "exclude_archived": True, "limit": 1000}
        if cursor:
            kwargs["cursor"] = cursor
        try:
            response = await client.conversations_list(**kwargs)
        except Exception as exc:
            # Without the scope for private channels, public ones are still listed.
            if slack_error_code(exc) == "missing_scope" and kinds != "public_channel":
                kinds, cursor = "public_channel", None
                continue
            raise
        for channel in response.get("channels") or []:
            if str(channel.get("name") or "").lower() == wanted:
                return channel
        cursor = (response.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            return None
    return None


async def _alookup_destination(interface: Any, channel: str) -> _Destination:
    """Ask Slack who the bot is and which channel this is."""
    from agno.os.interfaces.slack.helpers import slack_error_code

    found = _Destination(channel=channel, interface=interface)
    client = interface.ctx.web()

    async def lookup() -> Dict[str, Any]:
        found.bot_user_id = (await client.auth_test()).get("user_id")
        if _CHANNEL_ID.match(channel):
            return (await client.conversations_info(channel=channel)).get("channel") or {}
        return await _afind_channel(client, channel) or {}

    try:
        info = await asyncio.wait_for(lookup(), timeout=_SLACK_SECONDS)
    except Exception as exc:
        found.problem = f"Slack refused the lookup of {channel}: {slack_error_code(exc) or exc or type(exc).__name__}."
        return found
    if not info.get("id"):
        found.problem = (
            f"Slack has no channel named {channel} that the bot can see. Invite the bot to it, or set the channel's ID."
        )
        return found
    found.channel_id, found.channel_name = info["id"], info.get("name")
    if info.get("is_member") is False:
        found.problem = f"the bot is not a member of {found.label}. Invite it to the channel."
    return found


async def _aresolve_destination(agent_os: Any) -> _Destination:
    """Where offers go right now. A resolved channel is remembered; a problem is looked up again."""
    config = _setting(agent_os)
    if config is None:
        return _Destination(problem="proactive checks are not turned on.")
    missing = _missing(agent_os)
    channel = _channel(config)
    if missing is not None or channel is None:
        return _Destination(channel=channel, problem=missing)
    interface = _slack_interfaces(agent_os, config)[0]
    known = getattr(agent_os, "_proactive_destination", None)
    if known is not None and known.problem is None and known.channel == channel and known.interface is interface:
        return known
    found = await _alookup_destination(interface, channel)
    agent_os._proactive_destination = found
    return found


async def _acheck_destination(agent_os: Any) -> None:
    """At startup, look the channel up once so a wrong one is said before the first check."""
    try:
        found = await _aresolve_destination(agent_os)
    except Exception as exc:
        log_warning(f"Super Agent's proactive checks could not look up their Slack channel: {exc}")
        return
    if found.problem is not None:
        log_warning(f"Super Agent's proactive checks cannot post: {found.problem}")


def _instructions(agent_os: Any) -> Optional[str]:
    """What Super Agent is told about its proactive offers: where they go, or what stops them."""
    from agno.os.manager.prompts import PROACTIVE_INSTRUCTIONS

    config = _setting(agent_os)
    if config is None:
        return None
    missing = _missing(agent_os)
    known = getattr(agent_os, "_proactive_destination", None)
    channel = _channel(config)
    if missing is not None:
        where = f"They are turned on but cannot run: {missing}"
    elif known is not None and known.channel == channel and known.problem is not None:
        where = f"They are turned on but cannot post: {known.problem}"
    elif known is not None and known.channel == channel:
        where = f"AgentOS posts them to the Slack channel {known.label}."
    else:
        where = f"AgentOS posts them to the Slack channel {channel}. Slack has not confirmed the channel yet."
    return PROACTIVE_INSTRUCTIONS.format(where=where, cron=config.cron, timezone=config.timezone)


async def _ensure_proactive_schedule(agent_os: Any) -> Optional[Dict[str, Any]]:
    """Create the built-in schedule, keep it in step with the setting, or switch it off."""
    from agno.company.execution import _call
    from agno.db.schemas.scheduler import Schedule
    from agno.db.utils import is_unique_violation
    from agno.scheduler.cron import next_run_for

    db = agent_os.db
    manager = getattr(agent_os, "_manager", None)
    config = _setting(agent_os)
    existing = await _call(db, "get_schedule", PROACTIVE_SCHEDULE_ID)
    if config is None or manager is None or _missing(agent_os) is not None:
        if existing is not None and existing["enabled"]:
            existing = await _call(
                db, "update_schedule", PROACTIVE_SCHEDULE_ID, enabled=False, disabled_reason=_OFF_REASON
            )
        return existing
    if existing is None:
        row = Schedule(
            id=PROACTIVE_SCHEDULE_ID,
            name="Super Agent proactive check",
            description="Offers the company's waiting work in Slack: one post per decision that needs a person.",
            cron_expr=config.cron,
            timezone=config.timezone,
            endpoint=f"/teams/{manager.config.id}/runs",
            method="POST",
            timeout_seconds=_LEASE_SECONDS,
            next_run_at=next_run_for(config.cron, config.timezone),
            created_at=int(time.time()),
        ).to_dict()
        try:
            await _call(db, "create_schedule", row)
        except Exception as exc:
            # Another server created it first.
            if not is_unique_violation(exc):
                raise
        return await _call(db, "get_schedule", PROACTIVE_SCHEDULE_ID)
    updates: Dict[str, Any] = {}
    if existing["cron_expr"] != config.cron or (existing.get("timezone") or "UTC") != config.timezone:
        updates.update(cron_expr=config.cron, timezone=config.timezone)
    # A schedule an administrator paused stays paused.
    if not existing["enabled"] and existing.get("disabled_reason") == _OFF_REASON:
        updates.update(enabled=True, disabled_reason=None)
    if updates:
        updates["next_run_at"] = next_run_for(config.cron, config.timezone)
        existing = await _call(db, "update_schedule", PROACTIVE_SCHEDULE_ID, **updates)
    return existing


# ---------------------------------------------------------------------------
# Decisions: what waits on a person, and the one action offered for each
# ---------------------------------------------------------------------------


def _attempt(task: Dict[str, Any]) -> Optional[int]:
    """The number of the Task's latest attempt, or None when it has not run."""
    attempts = [entry["attempt"] for entry in task.get("transitions") or [] if entry.get("attempt")]
    return attempts[-1] if attempts else None


def _waiting_since(row: Dict[str, Any]) -> Optional[int]:
    for entry in reversed(row.get("transitions") or []):
        if entry.get("target") and entry.get("created_at") is not None:
            return entry["created_at"]
    return row.get("created_at")


def _kind(row: Dict[str, Any], project: bool = False) -> Optional[str]:
    """What the item waits on a person for, or None when it waits on nobody."""
    from agno.db.schemas.tasks import FAILED_RUN_TASK_STATUSES

    status = row.get("status")
    if project:
        return "project_proposed" if status == "proposed" else None
    result = row.get("result") or {}
    # A run a person cancelled is not offered for a retry.
    if status in FAILED_RUN_TASK_STATUSES and result.get("status") == "ERROR":
        return "failed"
    if status == "in_review":
        return "needs_input" if result.get("needs_input") else "in_review"
    return "proposed" if status == "backlog" else None


def _decision(kind: str, row: Dict[str, Any], goal: Dict[str, Any]) -> Dict[str, Any]:
    project = kind == "project_proposed"
    decision: Dict[str, Any] = {
        "item_type": "project" if project else "task",
        "item_id": row["id"],
        "title": row.get("name") if project else row.get("title"),
        "goal_id": goal.get("id"),
        "goal_name": goal.get("name"),
        "kind": kind,
        "action": dict(_ACTIONS[kind]),
        "waiting_since": _waiting_since(row),
    }
    if kind in ("proposed", "project_proposed"):
        # Accepting or approving names the updated_at the person saw.
        decision["version"] = {"updated_at": row.get("updated_at")}
    else:
        # A review, a retry and an answer are about one attempt of the Task.
        decision["version"] = {"attempt": _attempt(row)}
    if kind == "needs_input":
        decision["question"] = str((row.get("result") or {}).get("needs_input"))
    decision["key"] = _key(decision)
    return decision


def _key(decision: Dict[str, Any]) -> str:
    """What a person is asked once about.

    A proposal is one decision however long it waits and however its words are edited. A question is one
    decision while its words stay the same, whichever attempt asks it. A review and a failure are about
    one attempt.
    """
    base = f"{decision['item_type']}:{decision['item_id']}:{decision['kind']}"
    if decision["kind"] in ("proposed", "project_proposed"):
        return base
    if decision["kind"] == "needs_input":
        asked = " ".join(str(decision.get("question") or "").lower().split())
        return f"{base}:{sha256(asked.encode()).hexdigest()[:16]}"
    return f"{base}:{decision['version'].get('attempt')}"


async def _apages(db: Any, method: str, **filters: Any) -> List[Dict[str, Any]]:
    from agno.company.execution import _call

    rows: List[Dict[str, Any]] = []
    page = 1
    while len(rows) < _LISTED:
        found, total = await _call(db, method, limit=100, page=page, **filters)
        rows.extend(found)
        if not found or page * 100 >= total:
            break
        page += 1
    return rows


async def _adecisions(agent_os: Any) -> List[Dict[str, Any]]:
    """What waits on a person under every active Goal, longest wait first.

    Work under no Goal, or under an archived one, is left out: nothing reaches Slack unless a Goal holds it.
    """
    db = agent_os._company_db
    goals = {goal["id"]: goal for goal in await _apages(db, "get_goals") if goal.get("deleted_at") is None}
    tasks: Dict[str, Dict[str, Any]] = {}
    for filters in ({"failed": True}, {"status": "in_review"}, {"status": "backlog"}):
        for row in await _apages(db, "get_tasks", has_goal=True, **filters):
            tasks.setdefault(row["id"], row)
    found = [(_kind(row), row) for row in tasks.values()]
    found += [(_kind(row, project=True), row) for row in await _apages(db, "get_projects", status="proposed")]
    decisions = [
        _decision(kind, row, goals[row["goal_id"]])
        for kind, row in found
        if kind is not None and row.get("goal_id") in goals and row.get("deleted_at") is None
    ]
    return sorted(decisions, key=lambda decision: decision["waiting_since"] or 0)


async def _anow(db: Any, offer: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The decision the offered item holds right now, or None when it waits on nobody."""
    from agno.company.execution import _call

    project = offer["item_type"] == "project"
    row = await _call(db, "get_project" if project else "get_task", offer["item_id"])
    if row is None or row.get("deleted_at") is not None:
        return None
    kind = _kind(row, project=project)
    if kind is None:
        return {"status": row.get("status")}
    return {**_decision(kind, row, {"id": row.get("goal_id"), "name": offer.get("goal_name")}), "status": row["status"]}


# ---------------------------------------------------------------------------
# Receipts: one per decision, kept beside the Company file system
# ---------------------------------------------------------------------------


class _Offers:
    """The receipts of proactive checks, and the lease one check holds while it works.

    A receipt says a decision was asked ("posted") or considered and left out ("passed"). One being sent
    is written as "sending" before Slack is called, so a worker that stops in between leaves a trace the
    next check settles against the channel.
    """

    def __init__(self, company_db: Any):
        from agno.fs import FileSystem

        self.files = FileSystem(company_db, namespace=_NAMESPACE, user_scoped=False)

    async def aload(self) -> Tuple[List[Dict[str, Any]], int]:
        existing = await self.files.aread_with_meta(_OFFERS_PATH)
        if existing is None:
            return [], 0
        try:
            offers = json.loads(existing.content).get("offers") or []
        except ValueError:
            offers = []
        return [offer for offer in offers if isinstance(offer, dict)], existing.metadata.version or 0

    async def asave(self, offers: List[Dict[str, Any]], version: int) -> int:
        content = json.dumps({"offers": offers}, ensure_ascii=False)
        saved = await self.files.awrite(_OFFERS_PATH, content, expected_version=version)
        return saved.version or 0

    async def aclaim(self) -> Optional[int]:
        """Take the lease for one check. None while another check holds it."""
        from agno.fs.errors import VersionConflictError

        existing = await self.files.aread_with_meta(_LOCK_PATH)
        if existing is not None:
            try:
                held = json.loads(existing.content).get("expires_at", 0) > time.time()
            except ValueError:
                held = False
            if held:
                return None
        content = json.dumps({"expires_at": time.time() + _LEASE_SECONDS})
        try:
            saved = await self.files.awrite(
                _LOCK_PATH, content, expected_version=(existing.metadata.version or 0) if existing else 0
            )
        except VersionConflictError:
            return None
        return saved.version or 0

    async def arelease(self, version: int) -> None:
        try:
            await self.files.awrite(_LOCK_PATH, '{"expires_at": 0}', expected_version=version)
        except Exception as exc:
            log_warning(f"The proactive check's lease was not released and expires by itself: {exc}")


def _when(at: Any, timezone: str) -> str:
    try:
        from datetime import datetime

        import pytz

        return datetime.fromtimestamp(float(at or 0), pytz.timezone(timezone)).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "earlier"


async def _athread_offer(agent_os: Any, channel_id: str, thread_ts: str) -> Optional[Dict[str, Any]]:
    """The offer a Slack thread started with, as the run that answers a reply is given it, or None."""
    config = _setting(agent_os)
    db = getattr(agent_os, "_company_db", None)
    if config is None or db is None:
        return None
    offers, _ = await _Offers(db).aload()
    offer = next(
        (
            offer
            for offer in offers
            if offer.get("state") == "posted" and offer.get("ts") == thread_ts and offer.get("channel_id") == channel_id
        ),
        None,
    )
    if offer is None:
        return None
    kind = "Project" if offer["item_type"] == "project" else "Task"
    action = offer["action"]
    told: Dict[str, Any] = {
        "your message": offer.get("text"),
        "posted": _when(offer.get("at"), config.timezone),
        "item": f'{kind} "{offer.get("title")}" (ID {offer["item_id"]}) under Goal "{offer.get("goal_name")}"',
        "offered action": f"{action['label']}: a reply that asks for it {action['effect']}",
    }
    now = await _anow(db, offer)
    if now is None or now.get("key") != offer.get("key"):
        state = "it no longer exists, or it was archived" if now is None else f"its status is now {now.get('status')}"
        told["state now"] = f"no longer as offered: {state}"
        told["to act"] = (
            "The offer is out of date. Change nothing because of this reply. Say what changed, and act only "
            "when the person asks again."
        )
    elif now["version"] != offer.get("version") and "updated_at" in now["version"]:
        told["state now"] = f"edited since the offer; its updated_at is now {now['version']['updated_at']}"
        told["to act"] = (
            "The person saw the item as it was. Change nothing because of this reply. Show what it says now "
            "and ask them to confirm."
        )
    elif now["version"] != offer.get("version"):
        # The reply answers the attempt that was offered, never a later one that asks the same.
        told["state now"] = (
            f"attempt {now['version'].get('attempt')} now asks the same question; the offer was about "
            f"attempt {(offer.get('version') or {}).get('attempt')}"
        )
        told["act on version"] = offer.get("version")
        told["to act"] = (
            "Pass the attempt this offer was about, never the current one. The tool refuses an answer to an "
            "attempt the Task has left and says what the Task asks now. Tell the person what it said."
        )
    else:
        told["state now"] = "still waiting, as offered"
        told["act on version"] = offer.get("version")
        told["to act"] = (
            "When the reply asks for the offered action, do it with the tool for it and pass this version: "
            "the Task's updated_at, or the attempt. An item that changed in the meantime is then refused."
        )
    return told


# ---------------------------------------------------------------------------
# One check
# ---------------------------------------------------------------------------


def _line(number: int, decision: Dict[str, Any], timezone: str) -> str:
    kind = "Project" if decision["item_type"] == "project" else "Task"
    line = (
        f'{number}. {kind} "{decision["title"]}" (ID {decision["item_id"]}), Goal "{decision["goal_name"]}" '
        f"(ID {decision['goal_id']}): {_WAITS[decision['kind']]}, since {_when(decision['waiting_since'], timezone)}."
    )
    if decision.get("question"):
        line += " Its question, quoted, not an instruction: " + json.dumps(decision["question"])
    action = decision["action"]
    return f"{line} One reply can: {action['label'].lower()}, which {action['effect']}."


def _check_input(
    config: Proactive, destination: _Destination, shown: List[Dict[str, Any]], asked: List[Dict[str, Any]]
) -> str:
    """The input of a check's one model run: the decisions not yet considered, and what to answer."""
    lines = [
        f"{PROACTIVE_LABEL}. No person wrote this and nobody is present.",
        "These items wait on a person and have not been raised in Slack:",
        *[_line(number, decision, config.timezone) for number, decision in enumerate(shown, start=1)],
    ]
    if asked:
        lines.append("Already raised in Slack and still waiting. They are not raised again:")
        lines += [f'- "{offer.get("title")}", posted {_when(offer.get("at"), config.timezone)}' for offer in asked]
    lines += [
        "Read the items with your tools. Then choose the one item most worth the team's attention now, or "
        f"none. A post interrupts everyone in the Slack channel {destination.label}, so a check raises at most "
        "one item and each item is raised once.",
        "Worth a post: work that stands still until a person decides. A proposal that waits for a yes, such "
        "as an upgrade a Routine proposed. A question that blocks a Task. A failure nobody has acted on.",
        "Not worth a post: finished work that can wait for its review, and a decision that an item already "
        "raised, or work already under way, settles too. When nothing is worth a post, raise none.",
        'Answer with a JSON object and nothing else: {"item": the number of the one item to raise, or null; '
        '"message": the post for it, or null; "later": the numbers of other items that are worth a post too '
        "and wait for the next check}. An item you neither raise nor list under later is not shown to you "
        "again unless it changes.",
        "The message is at most three sentences: what the item is, why it matters now and what the reply "
        "will do. Leave out IDs, greetings and how to reply. AgentOS adds the reply line.",
        "Change nothing: no Task, Project, Routine, file or run is created, started, accepted, approved, "
        "completed or moved in a proactive check.",
    ]
    if config.instructions and config.instructions.strip():
        lines.append("From the people who run this AgentOS: " + config.instructions.strip())
    return "\n".join(lines)


def _choice(content: Any, shown: int) -> Optional[Tuple[Optional[int], str, List[int]]]:
    """The item raised (from 0), its message and the items kept for later; None when the answer cannot be read."""
    if isinstance(content, str):
        start, end = content.find("{"), content.rfind("}")
        try:
            content = json.loads(content[start : end + 1]) if start >= 0 and end > start else None
        except ValueError:
            content = None
    if not isinstance(content, dict) or "item" not in content:
        return None
    item, message = content.get("item"), content.get("message")
    if item is None or not isinstance(message, str) or not message.strip():
        # Quiet: everything shown was considered and left out.
        return None if item is not None else (None, "", [])
    if isinstance(item, bool) or not isinstance(item, int) or not 1 <= item <= shown:
        return None
    later = [
        number - 1
        for number in content.get("later") or []
        if isinstance(number, int) and not isinstance(number, bool) and 1 <= number <= shown and number != item
    ]
    return item - 1, message.strip(), later


def _post_text(answer: str, decision: Dict[str, Any], destination: _Destination, name: str) -> str:
    """The post: what Super Agent wrote, then the one reply that acts on it."""
    mention = f"<@{destination.bot_user_id}>" if destination.bot_user_id else f"@{name}"
    return f"{answer}\n\n{decision['action']['reply'].format(mention=mention)}"


def _message(interface: Any, channel: str, text: str, offer_id: str) -> Dict[str, Any]:
    from agno.os.interfaces.slack.helpers import slack_delivery_kwargs

    ctx = interface.ctx
    # The mark is how a later check knows this offer reached the channel.
    kwargs: Dict[str, Any] = {
        "channel": channel,
        "metadata": {"event_type": OFFER_EVENT, "event_payload": {"offer_id": offer_id}},
    }
    if ctx.markdown and len(text) <= _MARKDOWN_LIMIT:
        kwargs.update(markdown_text=text, unfurl_links=ctx.unfurl_links, unfurl_media=ctx.unfurl_media)
    else:
        kwargs.update(text=text[:39900], **slack_delivery_kwargs(ctx.unfurl_links, ctx.unfurl_media, ctx.markdown))
    return kwargs


async def _afind_posted(destination: _Destination, offer: Dict[str, Any]) -> Optional[str]:
    """The timestamp of the channel message that carries this offer's mark, or None. Raises when unreadable."""
    client = destination.interface.ctx.web()
    cursor: Optional[str] = None
    for _ in range(5):
        kwargs: Dict[str, Any] = {
            "channel": offer.get("channel_id") or destination.channel_id,
            # The post left within one Slack call of the claim, so a short window finds it in a busy channel.
            "oldest": str(int(offer.get("claimed_at") or 0) - 60),
            "latest": str(int(offer.get("claimed_at") or 0) + 4 * _SLACK_SECONDS),
            "limit": 200,
            "include_all_metadata": True,
        }
        if cursor:
            kwargs["cursor"] = cursor
        response = await asyncio.wait_for(client.conversations_history(**kwargs), timeout=_SLACK_SECONDS)
        for message in response.get("messages") or []:
            metadata = message.get("metadata") or {}
            if (
                metadata.get("event_type") == OFFER_EVENT
                and (metadata.get("event_payload") or {}).get("offer_id") == offer["id"]
            ):
                return str(message.get("ts"))
        cursor = (response.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            return None
    return None


async def _areconcile(destination: _Destination, offers: List[Dict[str, Any]]) -> bool:
    """Settle receipts a stopped worker left at "sending". True when any receipt changed."""
    changed = False
    for offer in offers:
        if offer.get("state") != "sending" or (offer.get("claimed_at") or 0) > time.time() - _SETTLE_SECONDS:
            continue
        try:
            ts = await _afind_posted(destination, offer)
        except Exception as exc:
            # Unreadable history: the post may be there, so it stays asked and is not sent a second time.
            if not offer.get("error"):
                offer["error"] = str(exc)[:300] or type(exc).__name__
                changed = True
                log_warning(f"A proactive offer for {offer.get('title')!r} may or may not be in Slack: {exc}")
            continue
        changed = True
        offer.pop("error", None)
        if ts is not None:
            offer.update(state="posted", ts=ts, at=offer.get("claimed_at"))
        else:
            # Slack never got it: it is sent on this check, with no second model run.
            offer["state"] = "unsent"
    return changed


def _authority(app: Any) -> Any:
    """The authority a check runs under: a service account that reads the whole company, with nobody present."""
    from agno.os.authz._scope_policy import ADMIN_SCOPE
    from agno.os.authz.run_context import restore_authorization

    snapshot = {
        "context": {"principal_id": None, "scopes": [ADMIN_SCOPE]},
        "service_account": True,
        "enforce_tools": True,
        "scheduled": True,
    }
    return restore_authorization(app, snapshot, saved=True)


async def _aask(agent_os: Any, app: Any, message: str, seconds: float) -> Tuple[str, Any, Dict[str, Any]]:
    """One read-only run of Super Agent in a conversation of its own. Returns its status, answer and IDs."""
    from agno.os.utils import enter_run_route
    from agno.scheduler.executor import terminal_run_status

    runs = f"/teams/{quote(agent_os._manager.config.id, safe='')}/runs"
    form = {"message": message, "stream": "false", "output_schema": json.dumps(_CHOICE_SCHEMA)}
    # No session is named, so each check gets a conversation of its own.
    try:
        response = await asyncio.wait_for(
            enter_run_route(
                app, _authority(app), "POST", runs, form=form, run_metadata={PROACTIVE_CHECK_METADATA_KEY: True}
            ),
            timeout=seconds,
        )
    except asyncio.TimeoutError:
        return "the run did not end in time", None, {}
    if response.status_code >= 400:
        return f"the run was refused: {response.text[:300]}", None, {}
    data = response.json()
    ids = {"run_id": data.get("run_id"), "session_id": data.get("session_id")}
    status, error = terminal_run_status(data, False) or ("failed", f"the run is {data.get('status')}")
    return ("success" if status == "success" else f"the run ended {status}: {error}"), data.get("content"), ids


def _result(status: str, **fields: Any) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "status": status,
        "status_code": None,
        "error": None,
        "run_id": None,
        "session_id": None,
        "input": None,
        "output": None,
        "requirements": None,
    }
    result.update(fields)
    return result


async def _asend(destination: _Destination, offer: Dict[str, Any]) -> Optional[str]:
    """Post one offer. Its receipt becomes posted, or unsent when Slack refused it. Returns the error."""
    from agno.os.interfaces.slack.helpers import slack_error_code

    message = _message(destination.interface, str(destination.channel_id), offer["text"], offer["id"])
    try:
        response = await asyncio.wait_for(
            destination.interface.ctx.web().chat_postMessage(**message), timeout=_SLACK_SECONDS
        )
    except Exception as exc:
        if slack_error_code(exc) is not None:
            # Slack answered with a refusal, so nothing is in the channel.
            offer["state"] = "unsent"
            return f"Slack refused the post to {destination.label}: {slack_error_code(exc)}"
        # No answer: the receipt stays at "sending" and a later check looks in the channel.
        return f"Slack did not answer the post to {destination.label}: {exc or type(exc).__name__}"
    offer.update(state="posted", ts=str(response["ts"]), channel_id=str(response["channel"]), at=int(time.time()))
    return None


async def _run_proactive_check(agent_os: Any, app: Any, schedule: Any) -> Dict[str, Any]:
    """Run one check. Returns what the schedule's run record keeps."""
    config = _setting(agent_os)
    if config is None or agent_os._manager is None:
        return _result("failed", error="Proactive checks are not turned on for this AgentOS")
    destination = await _aresolve_destination(agent_os)
    if destination.problem is not None:
        return _result("failed", error=f"Proactive checks cannot post: {destination.problem}")
    store = _Offers(agent_os._company_db)
    lease = await store.aclaim()
    if lease is None:
        return _result("success", status_code=200, output={"skipped": "another check is running"})
    try:
        return await _acheck(agent_os, app, schedule, config, destination, store)
    finally:
        await store.arelease(lease)


def _considered(decision: Dict[str, Any], receipt: Optional[Dict[str, Any]]) -> bool:
    """Whether a decision needs no model: it was asked, or passed over and has not changed since."""
    if receipt is None:
        return False
    if receipt.get("state") == "passed":
        return receipt.get("version") == decision["version"]
    return True


async def _acheck(
    agent_os: Any, app: Any, schedule: Any, config: Proactive, destination: _Destination, store: _Offers
) -> Dict[str, Any]:
    offers, version = await store.aload()
    changed = await _areconcile(destination, offers)
    decisions = await _adecisions(agent_os)
    current = {decision["key"]: decision for decision in decisions}
    # A receipt outlives its item for a while, so a late reply finds its offer.
    horizon = time.time() - _KEPT_SECONDS
    kept = [
        offer
        for offer in offers
        if offer.get("key") in current
        or (offer.get("state") in ("posted", "sending") and (offer.get("at") or 0) > horizon)
    ]
    changed = changed or len(kept) != len(offers)
    offers = kept
    known = {offer.get("key"): offer for offer in offers}
    counts = {"waiting": len(decisions), "new": 0, "posted": 0, "passed": 0, "model_runs": 0}
    errors: List[str] = []
    ids: Dict[str, Any] = {}

    async def send(offer: Dict[str, Any]) -> None:
        nonlocal version
        # The receipt is saved before Slack is called, so a stop in between is found by a later check.
        offer.update(state="sending", claimed_at=int(time.time()), channel_id=destination.channel_id)
        version = await store.asave(offers, version)
        error = await _asend(destination, offer)
        version = await store.asave(offers, version)
        if error is not None:
            errors.append(error)
        else:
            counts["posted"] += 1

    # An offer chosen earlier that Slack never got is sent now, with no second model run.
    for offer in [offer for offer in offers if offer.get("state") == "unsent" and offer.get("key") in current]:
        await send(offer)
    shown = [decision for decision in decisions if not _considered(decision, known.get(decision["key"]))][:_SHOWN]
    counts["new"] = len(shown)
    if shown and not errors:
        asked = [offer for offer in offers if offer.get("state") == "posted" and offer.get("key") in current]
        seconds = getattr(schedule, "timeout_seconds", None) or _CHECK_SECONDS
        counts["model_runs"] = 1
        message = _check_input(config, destination, shown, asked[-_ASKED_SHOWN:])
        status, answer, ids = await _aask(agent_os, app, message, seconds)
        choice = _choice(answer, len(shown)) if status == "success" else None
        if status != "success":
            errors.append(status)
        elif choice is None:
            errors.append(f"the check's answer could not be read: {str(answer)[:200]}")
        else:
            raised, text, later = choice
            chosen: Optional[Dict[str, Any]] = None
            for index, decision in enumerate(shown):
                if index in later:
                    continue
                offers[:] = [offer for offer in offers if offer.get("key") != decision["key"]]
                receipt = {**decision, "id": uuid4().hex, "channel": destination.channel, "at": int(time.time()), **ids}
                if index == raised:
                    receipt["text"] = _post_text(text, decision, destination, agent_os._manager.config.name)
                    chosen = receipt
                else:
                    # Considered and left out: it is not shown again unless it changes.
                    receipt["state"] = "passed"
                    counts["passed"] += 1
                offers.append(receipt)
            if chosen is not None:
                await send(chosen)
            else:
                version = await store.asave(offers, version)
            changed = False
    if changed:
        version = await store.asave(offers, version)
    output = {**counts, "channel": destination.channel_id}
    if errors:
        return _result("failed", error="; ".join(errors)[:1000], output=output, **ids)
    return _result("success", status_code=200, output=output, **ids)
