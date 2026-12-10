"""Validation and explicit lifecycle rules for Company tasks."""

import time
from typing import Any, Dict, List, Optional, Tuple


class CancelledProjectError(ValueError):
    pass


class OpenTaskLimitError(ValueError):
    """An automatic acceptance would exceed its Routine's limit on open Tasks."""


# An accepted Task is open until it is Done or Cancelled.
OPEN_TASK_STATUSES = ("ready", "in_progress", "in_review")

# The stages in which a Task may change Project. In progress is left out: a queued or running attempt
# is fenced against the Task's history, and its input was built from the Project it started in.
# Cancelled work is closed.
MOVABLE_TASK_STATUSES = ("backlog", "ready", "in_review", "done")
# Why a Task cannot change Project now. Each is a conflict with the Task's or the Project's state.
TASK_MOVE_REFUSAL = {
    "in_progress": "A Task that is In progress cannot change Project. Move it when its run has ended and it is In review",
    "cancelled": "A cancelled Task cannot change Project",
    "inactive": "An accepted Task moves only into an active Project",
    "policy": "A policy accepted this Task for its Project. Return it to Backlog, or accept it yourself, to move it",
    "automated": "Routine and Task runs cannot move an accepted Task; a person decides",
    "goal": "Only the person who accepted this Task may move it into a Goal's Project while it is Ready: its run "
    "would act for that Goal under their acceptance. Ask them, or return it to Backlog first",
}


# In progress is entered only by starting a run; review and completion need an earlier attempt.
TASK_TRANSITIONS = {
    "backlog": {"ready", "in_review", "done", "cancelled"},
    "ready": {"backlog", "in_progress", "in_review", "done", "cancelled"},
    "in_progress": {"backlog", "ready", "in_review", "done", "cancelled"},
    "in_review": {"backlog", "ready", "in_progress", "done", "cancelled"},
    "done": {"backlog", "ready", "in_review", "cancelled"},
    "cancelled": {"backlog", "ready", "in_review", "done"},
}


def validate_task_fields(fields: Dict[str, Any], goal_id: Optional[str] = None) -> None:
    """Identity, acceptance and lifecycle are never descriptive edits."""
    if goal_id is not None and "project_id" not in fields:
        raise ValueError("A Task is filed under a Goal together with its Project")
    unknown = set(fields) - {"title", "brief", "project_id", "evidence", "executor_type", "executor_id"}
    if unknown:
        raise ValueError(f"Unsupported task fields: {sorted(unknown)}")
    if fields.get("executor_type") is not None and fields["executor_type"] not in {
        "agent",
        "team",
        "workflow",
    }:
        raise ValueError("Invalid proposed executor type")
    if fields.get("executor_id") is not None and (
        not isinstance(fields["executor_id"], str) or not fields["executor_id"].strip()
    ):
        raise ValueError("Invalid proposed executor id")
    if fields.get("evidence") is not None and not isinstance(fields["evidence"], list):
        raise ValueError("evidence must be a list or None")
    if "title" in fields and (not isinstance(fields["title"], str) or not fields["title"].strip()):
        raise ValueError("title must be a non-empty string")
    if fields.get("brief") is not None and not isinstance(fields["brief"], str):
        raise ValueError("brief must be a string or None")
    if fields.get("project_id") is not None and (
        not isinstance(fields["project_id"], str) or not fields["project_id"].strip()
    ):
        raise ValueError("project_id must be a non-empty string or None")


# What a Task's context list may reference: a wiki page, a page of a Goal, another Task, a file a Task wrote.
TASK_CONTEXT_KINDS = ("wiki", "goal", "task", "file")
MAX_TASK_CONTEXT_ENTRIES = 50


def task_context_after(
    existing: Dict[str, Any], add: Optional[List[Dict[str, Any]]] = None, remove: Optional[List[str]] = None
) -> List[Dict[str, Any]]:
    """A Task's context list after entries are removed by id and others added. Callers persist atomically.

    The list changes at any status before Done or Cancelled. A reference the list already holds is not
    added twice. An id the list does not hold is an error, so a caller never believes it removed something.
    """
    if existing["status"] in {"done", "cancelled"}:
        raise ValueError(f"The context of a {existing['status']} Task cannot change")
    context = list(existing.get("context") or [])
    for entry_id in remove or []:
        kept = [entry for entry in context if entry.get("id") != entry_id]
        if len(kept) == len(context):
            raise LookupError(f"Context entry {entry_id} not found on this Task")
        context = kept
    held = {(entry.get("kind"), entry.get("ref")) for entry in context}
    for entry in add or []:
        if (entry["kind"], entry["ref"]) not in held:
            held.add((entry["kind"], entry["ref"]))
            context.append(entry)
    # Only an addition is refused for the size, so a list can always be made shorter.
    if add and len(context) > MAX_TASK_CONTEXT_ENTRIES:
        raise ValueError(f"A Task's context holds at most {MAX_TASK_CONTEXT_ENTRIES} entries")
    return context


def task_transition_blocker(task: Dict[str, Any], target: str, run_holding: bool = False) -> Optional[str]:
    """Name the error a move to target raises, or None when the Task allows it."""
    attempted = any("attempt" in entry for entry in task.get("transitions") or [])
    if target == "in_progress":
        if task["status"] not in {"ready", "in_progress", "in_review"} or not task.get("executor_id"):
            return "Only accepted work can be started"
        if task.get("executor_type") not in {"agent", "team", "workflow"}:
            return "Select a registered agent, team or workflow executor"
        if task["status"] == "in_review" and not attempted:
            return "A revision requires a previous Task attempt"
        if task_needs_input(task) is not None:
            return NEEDS_INPUT_BLOCKER
        return None
    if target not in TASK_TRANSITIONS.get(task["status"], set()):
        return f"Invalid task transition from {task['status']} to {target}"
    # An executing or paused run holds the Task in progress until it is cancelled.
    if run_holding:
        return f"Cancel the run with POST /company/runs/{task['job_id']}/cancel to leave In progress"
    # Review and completion reached from anywhere but the step before them need an earlier attempt.
    previous = {"in_review": "in_progress", "done": "in_review"}
    if target in previous and task["status"] != previous[target] and not attempted:
        return ("Review" if target == "in_review" else "Completion") + " requires a previous Task attempt"
    return None


# A direct start can still be withdrawn until its queue ticket reserves an attempt.
FINDING_ON_START = "_acknowledge_finding_on_start"


def task_finding_id(task: Dict[str, Any]) -> Optional[str]:
    """Read a Routine's link without interpreting application metadata on ordinary Tasks."""
    metadata = task.get("metadata") or {}
    if task.get("origin") != "routine":
        return None
    value = metadata.get("_agno_finding_id", metadata.get("finding_id"))
    return value if isinstance(value, str) and value else None


def _finding_needs_approval(task: Dict[str, Any]) -> bool:
    if not task_finding_id(task):
        return False
    if task["status"] == "backlog" or _cancelled_proposal(task):
        return True
    from agno.os.middleware.jwt import is_reserved_principal

    return not any(
        entry.get("target") == "ready"
        and entry.get("user_id")
        and not is_reserved_principal(entry["user_id"])
        and "auto_accept" not in entry
        for entry in task.get("transitions") or []
    )


def task_transition_fields(
    existing: Dict[str, Any],
    target: str,
    reason: str,
    accepted_by: Optional[str] = None,
    executor_type: Optional[str] = None,
    executor_id: Optional[str] = None,
    start_on_request: bool = False,
    automatic: bool = False,
    acknowledge_finding_on_start: Optional[str] = None,
) -> Dict[str, Any]:
    """Build lifecycle fields after validating a transition; callers persist atomically.

    An acceptance that names another executor than the one the Task's work is with changes its
    executor. That entry records worker_changed: the executor it left and, when that executor ran
    an attempt, the session of its runs. The Task then takes a new session and has no current run,
    so the new executor starts from the brief, apart from the earlier executor's conversation,
    files and result. The reason of the change stays on this entry for people to read and is not
    given to the new executor. Earlier attempts stay in the Task's history and in the sessions it lists.

    start_on_request holds an acceptance from Backlog: the automation tick leaves the Task Ready until
    someone starts it. A Task created to be started later is held without it.
    """
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("A transition requires a non-empty reason")
    # A Ready Task is accepted again only to change its executor.
    regiven = target == "ready" and existing["status"] == "ready"
    if target not in TASK_TRANSITIONS.get(existing["status"], set()) and not regiven:
        raise ValueError(f"Invalid task transition from {existing['status']} to {target}")
    # In progress is entered only by starting a run, which applies its own rules.
    blocker = None if target == "in_progress" or regiven else task_transition_blocker(existing, target)
    if blocker is not None:
        raise ValueError(blocker)
    if target == "ready" and _finding_needs_approval(existing):
        from agno.os.middleware.jwt import is_reserved_principal
        from agno.run.authorization import current_authorization

        authority = current_authorization()
        if (
            automatic
            or is_reserved_principal(accepted_by)
            or (
                authority is not None
                and (
                    authority.service_account
                    or authority.scheduled
                    or is_reserved_principal(authority.context.principal_id)
                )
            )
        ):
            raise PermissionError("A Task proposed with a Finding needs human approval")
    now = int(time.time())
    fields: Dict[str, Any] = {"status": target, "updated_at": now}
    entry: Dict[str, Any] = {
        "from": existing["status"],
        "target": target,
        "reason": reason,
        "user_id": accepted_by,
        "created_at": now,
    }
    if target == "ready":
        if (
            executor_type not in {"agent", "team", "workflow"}
            or not isinstance(executor_id, str)
            or not executor_id.strip()
        ):
            raise ValueError("Ready requires an executor type and id")
        fields.update(executor_type=executor_type, executor_id=executor_id, accepted_by=accepted_by, accepted_at=now)
        if (
            acknowledge_finding_on_start
            and accepted_by
            and existing["status"] == "backlog"
            and task_finding_id(existing) == acknowledge_finding_on_start
        ):
            entry[FINDING_ON_START] = acknowledge_finding_on_start
        held = task_worker(existing)
        if regiven and held == (executor_type, executor_id):
            raise ValueError("The Task is already Ready for that executor")
        if held is not None and held != (executor_type, executor_id):
            entry["worker_changed"] = {"from": {"executor_type": held[0], "executor_id": held[1]}}
            if _session_attempt(existing) is not None:
                entry["worker_changed"]["session_id"] = existing.get("session_id")
                fields.update(session_id=_next_session_id(existing), job_id=None, result=None)
    elif executor_type is not None or executor_id is not None:
        raise ValueError("Only Ready can set an executor")
    if target == "backlog":
        fields.update(accepted_by=None, accepted_at=None)
        # A proposal that was cancelled comes back with the executor it suggests. Nothing was accepted.
        if not _cancelled_proposal(existing):
            fields.update(executor_type=None, executor_id=None)
    asked = task_needs_input(existing)
    if target == "ready" and asked is not None and "worker_changed" not in entry:
        # The reason of this return is a person's answer, kept with the question and the attempt it answers.
        entry["answers"] = {"attempt": asked["attempt"], "question": asked["question"]}
    fields["transitions"] = [*(existing.get("transitions") or []), entry]
    ended = (existing.get("result") or {}).get("status") in ("ERROR", "CANCELLED")
    if target == "ready" and existing["status"] == "in_progress" and ended:
        # The return answers a run that failed or was cancelled, so its reason is a reply to that run.
        # The same move on a queued attempt withdraws it, and the reason of that is a note.
        fields["transitions"][-1]["ended_run"] = existing.get("job_id")
    if target == "ready":
        from agno.run.authorization import AUTHORIZATION_KEY, authorization_snapshot

        fields["transitions"][-1][AUTHORIZATION_KEY] = authorization_snapshot()
        # A person asked for this Task to be added, not done, and it waited for their confirmation.
        # Accepted now, it is held until someone starts it, like a Task that was added accepted.
        # So is a Task accepted in chat: accepting does not start it.
        asked_to_add = (existing.get("metadata") or {}).get("start_on_request")
        if existing["status"] == "backlog" and (start_on_request or asked_to_add):
            fields["transitions"][-1]["start_on_request"] = True
        # A Ready Task that changes executor keeps the hold of the acceptance it replaces. A Task
        # brought back from Cancelled is held: nobody asked for it to start.
        acceptances = [item for item in existing.get("transitions") or [] if item.get("target") == "ready"]
        if existing["status"] == "cancelled" or (regiven and acceptances and acceptances[-1].get("start_on_request")):
            fields["transitions"][-1]["start_on_request"] = True
    return fields


def _session_attempt(task: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The latest attempt that ran in the Task's current session, or None when none has."""
    for entry in reversed(task.get("transitions") or []):
        if "attempt" in entry:
            return entry
        if (entry.get("worker_changed") or {}).get("session_id"):
            return None
    return None


def _cancelled_proposal(task: Dict[str, Any]) -> bool:
    """Whether the Task is cancelled and was a proposal when it was cancelled."""
    if task["status"] != "cancelled":
        return False
    steps = [entry for entry in task.get("transitions") or [] if entry.get("target") == "cancelled"]
    return not steps or steps[-1].get("from") == "backlog"


def task_worker(task: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """The executor the Task's work is with, as (type, id), or None when it is with nobody.

    An accepted Task is with the executor it is accepted for. A Task returned to Backlog after an
    attempt is still with the executor that attempt recorded: its session holds that executor's runs.
    A proposal's suggested executor has nothing yet, also when the proposal was cancelled.
    """
    proposal = task["status"] == "backlog" or _cancelled_proposal(task)
    if not proposal and task.get("executor_type") and task.get("executor_id"):
        return task["executor_type"], task["executor_id"]
    attempt = _session_attempt(task) or {}
    if attempt.get("executor_type") and attempt.get("executor_id"):
        return attempt["executor_type"], attempt["executor_id"]
    return None


def task_sessions(task: Dict[str, Any]) -> List[str]:
    """Every session the Task's attempts ran in, oldest first, ending with its current one."""
    left = [(entry.get("worker_changed") or {}).get("session_id") for entry in task.get("transitions") or []]
    sessions = [session for session in left if session]
    if task.get("session_id"):
        sessions.append(task["session_id"])
    return sessions


def _next_session_id(task: Dict[str, Any]) -> str:
    """The session of the Task's next executor. The same change of executor always names the same session."""
    from uuid import NAMESPACE_URL, uuid5

    return str(uuid5(NAMESPACE_URL, f"agno:company:task:{task['id']}:session:{len(task_sessions(task)) + 1}"))


# The stages in which a Task whose last run failed or was cancelled is found. A run's end moves the Task
# to review. A Task stored before that, and one a run could not move, is still In progress.
FAILED_RUN_TASK_STATUSES = ("in_progress", "in_review")

_RUN_END_REASONS = {
    "COMPLETED": "Execution completed; human review required",
    "CANCELLED": "Run cancelled; a person retries the Task, sends it back or closes it",
}

# The key of a Task result that holds the question its run left for a person.
NEEDS_INPUT_KEY = "needs_input"


def task_run_end_fields(existing: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, Any]:
    """The lifecycle fields of a Task whose run has ended; callers persist them with the result.

    Every ended run moves the Task to review, whatever its outcome, so a Task is In progress only
    while something is queued or running for it. The result says whether the run completed, failed
    or was cancelled, and holds the question of a run that ended to ask a person.
    """
    reason = _RUN_END_REASONS.get(
        str(result.get("status")), "Run failed; a person retries the Task, sends it back or closes it"
    )
    if result.get(NEEDS_INPUT_KEY):
        reason = "Run ended with a question for a person; their answer starts the next attempt"
    fields = task_transition_fields(existing, "in_review", reason)
    if result.get("status") != "COMPLETED":
        # This review follows a run that did not finish. What people replied to the Task before that
        # run still waits for an attempt that acts on it.
        fields["transitions"][-1]["ended_run"] = existing.get("job_id")
    return fields


def task_waiting_since(task: Dict[str, Any]) -> Optional[int]:
    """When the Task entered its current status: its last change of status, or its creation when it has none.

    An edit of the Task adds nothing to its history. A move to another Project and a Ready Task given to
    another executor are in the history without a change of status. None of them restarts the wait.
    """
    for entry in reversed(task.get("transitions") or []):
        changed = entry.get("target") and entry.get("from") != entry["target"]
        if changed and entry.get("created_at") is not None:
            return entry["created_at"]
    return task.get("created_at")


def task_attempt(task: Dict[str, Any]) -> Optional[int]:
    """The number of the Task's latest attempt, or None when it has not run."""
    attempts = [entry["attempt"] for entry in task.get("transitions") or [] if entry.get("attempt")]
    return attempts[-1] if attempts else None


def task_attempt_answered(task: Dict[str, Any]) -> bool:
    """Whether a person already answered the latest attempt's question."""
    for entry in reversed(task.get("transitions") or []):
        if entry.get("answers"):
            return True
        if entry.get("attempt"):
            break
    return False


# What a Task that needs input is called where a status is put in words.
NEEDS_INPUT_MEANING = "its run asked a person a question, waiting for the answer"
# What a person does with a Task that needs input, as a name for code and a label for a page.
NEEDS_INPUT_ACTION = {"name": "answer_and_retry", "label": "Answer and retry"}
NEEDS_INPUT_BLOCKER = "This Task needs input: answer its question, and the next attempt starts with the answer"


def task_needs_input(task: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """What a Task in review waits on a person for, or None when its run asked nothing.

    The item holds the question, the attempt that asked it and the action that is open. An answer names
    that attempt, so it reaches the question the person read and no later one. The answer starts a new
    attempt of the Task. A component that paused inside the attempt is not continued by it.
    """
    result = task.get("result") or {}
    if task.get("status") != "in_review" or not result.get(NEEDS_INPUT_KEY) or task_attempt_answered(task):
        return None
    effect = "The answer is given to a new attempt of the Task, with the question."
    paused = [entry for entry in result.get("invoked") or [] if entry.get("status") == "PAUSED"]
    if paused:
        names = ", ".join(f"{entry.get('type')} {entry.get('id')}" for entry in paused)
        effect += f" The paused run of {names} is not continued: the new attempt works from the answer."
    # The item repeats the Task's ids and title, so it can be shown or kept apart from the Task.
    return {
        "kind": NEEDS_INPUT_KEY,
        "task_id": task.get("id"),
        "goal_id": task.get("goal_id"),
        "title": task.get("title"),
        "attempt": task_attempt(task),
        "question": result[NEEDS_INPUT_KEY],
        "waiting_since": task_waiting_since(task),
        "action": {**NEEDS_INPUT_ACTION, "effect": effect},
    }


def public_task(task: Dict[str, Any]) -> Dict[str, Any]:
    """Keep persisted caller claims out of API and tool results, and say what the Task waits on and since when."""
    from agno.run.authorization import AUTHORIZATION_KEY

    return {
        **task,
        "waiting_since": task_waiting_since(task),
        "needs_input": task_needs_input(task),
        "transitions": [
            {k: v for k, v in entry.items() if k not in (AUTHORIZATION_KEY, FINDING_ON_START)}
            for entry in task.get("transitions", [])
        ],
    }


# What each Task status means to a person reading it.
TASK_STATUS_MEANING = {
    "backlog": "proposed, not accepted",
    "ready": "accepted, not started",
    "in_progress": "started",
    "in_review": "finished, waiting for review",
    "done": "done",
    "cancelled": "cancelled",
}


def task_next_attempt(task: Dict[str, Any]) -> int:
    """A new run takes the attempt after the highest one recorded on the Task."""
    return max((entry["attempt"] for entry in task.get("transitions") or [] if "attempt" in entry), default=0) + 1


def task_run_id(task_id: str, attempt: int) -> str:
    """The same Task attempt always names the same ordinary queued run."""
    from uuid import NAMESPACE_URL, uuid5

    return str(uuid5(NAMESPACE_URL, f"agno:company:task:{task_id}:attempt:{attempt}"))


def task_run_fields(
    existing: Dict[str, Any],
    attempt: int,
    user_id: Optional[str],
    run_db_id: Optional[str] = None,
    session_user_id: Optional[str] = None,
    requested_from: Optional[Dict[str, Any]] = None,
    context_sent: Optional[List[Dict[str, Any]]] = None,
    automatic_dispatch: Optional[bool] = None,
) -> Dict[str, Any]:
    """Reserve execution in the Task lifecycle, retaining the session across attempts.

    requested_from names the conversation that asked for this attempt (session, run and team ids).
    context_sent lists the context entries the attempt's input carried, each with the version sent.
    """
    from uuid import NAMESPACE_URL, uuid5

    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
        raise ValueError("attempt must be a positive integer")
    blocker = task_transition_blocker(existing, "in_progress")
    if blocker is not None:
        raise ValueError(blocker)
    history = existing.get("transitions") or []
    if attempt != task_next_attempt(existing):
        raise ValueError("Start the next Task attempt, or retry the original attempt")
    now = int(time.time())
    session_id = existing.get("session_id") or str(uuid5(NAMESPACE_URL, f"agno:company:task:{existing['id']}"))
    return {
        "session_id": session_id,
        "job_id": task_run_id(existing["id"], attempt),
        "status": "in_progress",
        "updated_at": now,
        "result": None,
        "transitions": [
            *history,
            {
                "from": existing["status"],
                "target": "in_progress",
                "reason": "Task execution requested",
                "user_id": user_id,
                "started_by": user_id,
                **({"automatic_dispatch": automatic_dispatch} if automatic_dispatch is not None else {}),
                "session_user_id": session_user_id if session_user_id is not None else existing.get("user_id"),
                "created_at": now,
                "attempt": attempt,
                "run_db_id": run_db_id,
                # Who ran this attempt and where its runs are, which a later change of executor leaves behind.
                "executor_type": existing.get("executor_type"),
                "executor_id": existing.get("executor_id"),
                "session_id": session_id,
                **({"requested_from": _requested_from(requested_from)} if requested_from else {}),
                **({"context_sent": context_sent} if context_sent else {}),
            },
        ],
    }


def _requested_from(value: Dict[str, Any]) -> Dict[str, str]:
    """Keep only the conversation identifiers, as strings, so the Task history stays small and safe."""
    return {key: value[key] for key in ("session_id", "run_id", "team_id") if isinstance(value.get(key), str)}


def _acceptance_count(histories, routine_id, policy):
    # Each row is one work record; repeated acceptance spends its budget once.
    return sum(
        any(
            entry.get("target") in {"ready", "done"}
            and (entry.get("auto_accept") or {}).get("routine_id") == routine_id
            and entry["auto_accept"].get("policy") == policy
            for entry in (history or [])
        )
        for history in histories
    )
