"""A message of the person that a stopped server cut before Super Agent replied, and what the next turn is told.

A turn running on the durable queue whose worker is lost or shut down is failed by the queue, which
stamps the stored run with the cause. The next turn of the conversation reads those runs and tells Super Agent
what was asked, which work the turn is recorded to have touched and which of its tools returned before it was
cut. Nothing is written here, and the turn is never run again: it may have started work.

A cut turn is named until a later turn of the person ends with a reply. A turn that was told and then
failed, was cancelled or paused did not answer the person, so the next turn is told again, and so is
that paused turn when it is continued.
"""

from datetime import datetime, timezone
from typing import Any, Callable, List, Optional

from agno.db.schemas.scheduler import FINISHED_WORK_REPORT_METADATA_KEY
from agno.os.manager.linked_work import LINKED_WORK_KEY
from agno.run.authorization import in_finished_work_report
from agno.run.base import RunErrorCause
from agno.utils.log import log_warning

# Cut turns named in one note, newest first.
_NAMED = 3
_INPUT_LENGTH = 1500


def _status(run: Any) -> str:
    status = getattr(run, "status", None)
    return str(getattr(status, "value", status) or "").upper()


def _input_text(run: Any) -> Optional[str]:
    run_input = getattr(run, "input", None)
    content = getattr(run_input, "input_content", run_input)
    return content if isinstance(content, str) else None


def _is_report(run: Any) -> bool:
    """Whether a stored run is a finished-work report: AgentOS wrote its input, not the person.

    A run that was saved carries the mark or is not a report. One killed before its first save
    stored no metadata, so only then does the label on its input count."""
    from agno.os.manager.finished_work import FINISHED_WORK_LABEL

    metadata = getattr(run, "metadata", None)
    if isinstance(metadata, dict) and metadata:
        return bool(metadata.get(FINISHED_WORK_REPORT_METADATA_KEY))
    return (_input_text(run) or "").startswith(FINISHED_WORK_LABEL)


# The causes that mean the server stopped under the turn.
_STOPPED = {RunErrorCause.worker_lost.value, RunErrorCause.worker_shutdown.value}


def _worker_stopped(run: Any) -> bool:
    cause = getattr(run, "error_cause", None)
    return _status(run) == "ERROR" and getattr(cause, "value", cause) in _STOPPED


def _cut_turns(session: Any, run_context: Any, team_id: Any) -> List[Any]:
    """The person's turns the queue failed for a stopped worker since the last turn that ended, newest first."""
    current = getattr(run_context, "run_id", None)
    found: List[Any] = []
    for run in reversed(getattr(session, "runs", None) or []):
        if getattr(run, "parent_run_id", None) is not None or getattr(run, "team_id", None) != team_id:
            continue
        if getattr(run, "run_id", None) == current or _is_report(run):
            continue
        if _worker_stopped(run):
            found.append(run)
        # A later turn that ended was told about the cut turns before it.
        elif _status(run) == "COMPLETED":
            break
    return found


def _one_line(text: str) -> str:
    cleaned = " ".join(text.split()).replace('"', "'")
    return cleaned if len(cleaned) <= _INPUT_LENGTH else cleaned[: _INPUT_LENGTH - 3] + "..."


def _touched(run: Any) -> List[str]:
    """The Tasks and background runs a tool of that turn returned a result for: the turn added,
    started, acted on or only read each one. The state does not record which."""
    state = getattr(run, "session_state", None)
    listed = state.get(LINKED_WORK_KEY) if isinstance(state, dict) else None
    named = []
    for entry in listed if isinstance(listed, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        if entry.get("receipt_in") != run.run_id:
            continue
        if entry.get("kind") == "task":
            named.append(f"Task {entry['id']}")
        elif entry.get("kind") == "run":
            name = _one_line(str(entry.get("name") or entry.get("component_id") or ""))[:80]
            named.append(f'background run {entry["id"]} of {entry.get("component_type")} "{name}"')
    return named


def _saved_tools(run: Any) -> List[str]:
    """The tools of that turn with a call that returned before it was cut, each named once in the order called.
    A call still running when it was cut has no saved result, and a call that failed saved only its error:
    neither names its tool."""
    named = []
    for tool in getattr(run, "tools", None) or []:
        if getattr(tool, "tool_call_error", None) or getattr(tool, "result", None) is None:
            continue
        name = getattr(tool, "tool_name", None)
        if not isinstance(name, str) or name in named:
            continue
        named.append(name)
    return named


def _note(runs: List[Any]) -> Optional[str]:
    lines = []
    for run in runs[:_NAMED]:
        text = _input_text(run)
        said = f'"{_one_line(text)}"' if text else "a message that was not text"
        at = getattr(run, "created_at", None)
        when = (
            datetime.fromtimestamp(at, timezone.utc).strftime(" at %H:%M UTC on %Y-%m-%d")
            if isinstance(at, (int, float)) and not isinstance(at, bool)
            else ""
        )
        touched = _touched(run)
        work = (
            "Recorded as added, started, acted on or read by it before it was cut: "
            + "; ".join(touched)
            + '. Their state now is under "Work started from this conversation".'
            if touched
            else "No Task or background run is recorded as added, started, acted on or read by it."
        )
        tools = _saved_tools(run)
        saved = (
            "Tools with a call that returned before it was cut, whose results are not in this conversation: "
            + ", ".join(tools)
            + ".\n  "
            if tools
            else ""
        )
        lines.append(f"- Sent{when}: {said}\n  {saved}{work}")
    if not lines:
        return None
    one = len(lines) == 1
    return (
        f"{'A message' if one else 'Messages'} from the person that got no reply (from AgentOS, not written by "
        "the person): the server stopped or restarted while you were working on "
        f"{'it' if one else 'them'}. The person was shown an error and no answer. Nothing was run again.\n"
        + "\n".join(lines)
        + "\nThis record ends at the last tool results that turn saved. Work it started after that, such as a Task, "
        "a background run or an agent it was waiting for, may exist and is not listed here. Start your reply by "
        "telling the person that this message was cut off by a restart, what it asked for, what is recorded for it, "
        "and that other work may have started that is not recorded. Do not ask them what it was. Do not do it again "
        "unless they ask you to here: offer to."
    )


def _cancelled_dispatches(session: Any, run_context: Any, team_id: str) -> Optional[str]:
    """Keep recent attempts visible even when normal history skips a cancelled turn."""
    attempts = []
    for run in reversed((getattr(session, "runs", None) or [])[-20:]):
        if (
            getattr(run, "team_id", None) != team_id
            or getattr(run, "user_id", None) != getattr(run_context, "user_id", None)
            or getattr(run, "parent_run_id", None)
            or _status(run) != "CANCELLED"
        ):
            continue
        for tool in getattr(run, "tools", None) or []:
            name = getattr(tool, "tool_name", None)
            if name not in ("run_agent", "run_team", "run_workflow", "start_background_run"):
                continue
            args = getattr(tool, "tool_args", None)
            if not isinstance(args, dict):
                continue
            key = "component_id" if name == "start_background_run" else name[4:] + "_id"
            target = _one_line(str(args.get(key) or "unknown"))[:80]
            attempts.append(f'{run.run_id}: {name} for "{target}"')
            if len(attempts) == _NAMED:
                break
        if len(attempts) == _NAMED:
            break
    if not attempts:
        return None
    return (
        "Recent cancelled Super Agent turns in this conversation (records only). "
        "These calls were attempted. Cancellation of the parent does not establish the delegated run's status. "
        "Check linked work before reporting a result. Do not repeat the work without a request.\n" + "\n".join(attempts)
    )


class InterruptedTurns:
    """Read the person's turns that a stopped worker cut and write the note for the next turn.

    team returns Super Agent's Team, whose id marks the conversation's own runs."""

    def __init__(self, team: Callable[[], Any]):
        self.team = team

    def read(self, run_context: Any, session: Any = None) -> Optional[str]:
        try:
            if session is None or in_finished_work_report(run_context):
                return None
            team = self.team()
            cut = _note(_cut_turns(session, run_context, team.id))
            if getattr(team, "voice", None) is None:
                return cut
            attempts = _cancelled_dispatches(session, run_context, team.id)
            return "\n\n".join(part for part in (cut, attempts) if part) or None
        except Exception as exc:
            log_warning(f"Could not read the turns a restart cut in this conversation: {exc}")
            return None

    async def aread(self, run_context: Any, session: Any = None) -> Optional[str]:
        # Nothing is awaited: the session is already loaded.
        return self.read(run_context, session)
