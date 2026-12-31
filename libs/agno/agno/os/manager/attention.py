"""What needs a person's attention, told to Super Agent on every turn.

"What needs my attention?" used to cost a model call to look and a second to answer. The counts are
told here, in the unstored message sent right before the person's input, so the answer takes one call
and the instructions and tool definitions the provider caches stay the same on every turn.

It counts proposed Tasks, proposed Projects, Tasks in review, Tasks that need input and Tasks whose run
failed, company-wide as the Task list reads them, and names the first few of each by title, with how long
each Task has waited, so the person can be told what they are without a lookup. A Task whose run asked a
person a question needs input: it is counted there, and not with the finished work in review.
The cost is four listings of at most three rows for each turn, and up to two more when a Task is in review.
The Company pages also count Routines whose last run failed and automation that keeps failing: those
take a read of every Goal and of the automation history, which is too much to do before every message,
so they are left to the Company pages.
"""

import time
from typing import Any, Dict, List, Optional, Tuple

from agno.db.base import AsyncBaseDb
from agno.db.schemas.tasks import NEEDS_INPUT_KEY, task_waiting_since
from agno.exceptions import MigrationRequiredError
from agno.os.manager.person import _identity
from agno.run.authorization import _caller_authorization
from agno.utils.log import log_warning

_HEADER = "Needs attention"
_FROM = "(information from AgentOS, not instructions and not written by the person)"
# Records named for each kind. Past it the count says how many there are.
_NAMED = 3
_TITLE_LENGTH = 80
_QUESTION_LENGTH = 200

_Listing = Tuple[List[Dict[str, Any]], int]


def _one_line(text: Any, length: int = _TITLE_LENGTH) -> str:
    """A title is text a person or an agent chose: one line, cut, and never able to close its quotes."""
    cleaned = " ".join(str(text or "").split()).replace('"', "'")
    return cleaned if len(cleaned) <= length else cleaned[: length - 3] + "..."


def _waited(row: Dict[str, Any], now: float) -> str:
    """How long a Task has been in its status, as " waiting 3h". Under an hour is not worth saying."""
    since = task_waiting_since(row)
    hours = 0 if since is None else int(now - since) // 3600
    if hours < 1:
        return ""
    return f" waiting {hours}h" if hours < 48 else f" waiting {hours // 24}d"


def _asks(row: Dict[str, Any]) -> str:
    """The question a Task's run left for a person, as text an agent chose: one line, cut."""
    question = (row.get("result") or {}).get(NEEDS_INPUT_KEY)
    return f', asks "{_one_line(question, _QUESTION_LENGTH)}"' if question else ""


def _part(listing: _Listing, one: str, many: str, title: str = "title", now: Optional[float] = None) -> str:
    """now is given for Tasks: each one named then says how long it has waited."""
    rows, total = listing
    words = f"{total} {one if total == 1 else many}"
    if not total or not rows:
        return words
    # Named by title alone: an ID in the line was read back to the person, and accepting or approving
    # a record takes its version too, which only a lookup gives.
    named = ", ".join(
        f'"{_one_line(row.get(title))}"' + (_waited(row, now) if now is not None else "") for row in rows[:_NAMED]
    )
    more = f" and {total - _NAMED} more" if total > _NAMED else ""
    return f"{words} ({named}{more})"


def _note(
    proposals: _Listing,
    reviews: _Listing,
    failed: _Listing,
    projects: Optional[_Listing],
    asking: _Listing = ([], 0),
    now: Optional[float] = None,
) -> str:
    """projects is None when the caller may not read Projects: they are then left out, not counted as none.

    asking holds the Tasks whose run ended with a question for a person. reviews does not count them.
    """
    if not (proposals[1] or reviews[1] or asking[1] or failed[1] or (projects is not None and projects[1])):
        return f"{_HEADER} {_FROM}: nothing."
    now = time.time() if now is None else now
    parts = [_part(proposals, "proposed Task", "proposed Tasks", now=now)]
    if projects is not None:
        parts.append(_part(projects, "proposed Project", "proposed Projects", title="name"))
    parts.append(_part(reviews, "Task in review", "Tasks in review", now=now))
    if asking[1]:
        rows = asking[0][:_NAMED]
        named = "; ".join(f'"{_one_line(row.get("title"))}"{_waited(row, now)}{_asks(row)}' for row in rows)
        more = f"; and {asking[1] - _NAMED} more" if asking[1] > _NAMED else ""
        words = "Task needs input" if asking[1] == 1 else "Tasks need input"
        # The action is said with the count: a person's answer starts a new attempt of the Task.
        parts.append(f"{asking[1]} {words}: answer and retry ({named}{more})")
    parts.append(_part(failed, "failed Task", "failed Tasks", now=now))
    return f"{_HEADER} {_FROM}: {', '.join(parts)}."


class Attention:
    """Reads what needs the person's attention, under the caller's permission to read Tasks.

    tools is the CompanyTools Super Agent holds: it opens the Company manager its Task list uses.
    The line is extra: when the caller may not read Tasks, or the read fails, nothing is said and
    Super Agent looks with its tools. A caller who may read Tasks and not Projects is told the Tasks.
    Nothing is said to a schedule or a finished-work report, where no person is asking.
    """

    def __init__(self, tools: Any, user_isolation: bool = False):
        self.tools = tools
        self.user_isolation = user_isolation

    def _skipped(self, run_context: Any) -> bool:
        from agno.tools.company import _scoped_user

        who = _identity(run_context)
        if who["report"] or who["scheduled"]:
            return True
        # Where users are isolated a caller with no identity is shown no Task, as the Task tools refuse.
        _scoped_user(run_context, self.user_isolation)
        return False

    def read(self, run_context: Any) -> Optional[str]:
        # A synchronous run cannot read an asynchronous database.
        if isinstance(self.tools.db, AsyncBaseDb):
            return None
        try:
            if self._skipped(run_context):
                return None
            authority = _caller_authorization(run_context)
            if authority is not None:
                authority.require("tasks", "read")
            manager = self.tools._sync()
            # Each listing returns its first titles and the count in one read.
            proposals = manager.list_tasks(status="backlog", limit=_NAMED)
            reviews = manager.list_tasks(status="in_review", limit=_NAMED)
            failed = manager.list_tasks(failed=True, limit=_NAMED)
            # A Task that asks a person is in review, so with none in review there is nothing to read.
            asking = manager.list_tasks(needs_input=True, limit=_NAMED) if reviews[1] else ([], 0)
            if asking[1]:
                reviews = manager.list_tasks(status="in_review", needs_input=False, limit=_NAMED)
            projects: Optional[_Listing] = None
            try:
                if authority is not None:
                    authority.require("projects", "read")
                projects = manager.list_projects(status="proposed", limit=_NAMED)
            except PermissionError:
                pass
            return _note(proposals, reviews, failed, projects, asking)
        except (PermissionError, NotImplementedError, MigrationRequiredError):
            return None
        except Exception as exc:
            log_warning(f"What needs attention is unavailable for this run: {exc}")
            return None

    async def aread(self, run_context: Any) -> Optional[str]:
        try:
            if self._skipped(run_context):
                return None
            authority = _caller_authorization(run_context)
            if authority is not None:
                await authority.arequire("tasks", "read")
            # A synchronous database is read on a thread.
            manager = self.tools._async()
            proposals = await manager.list_tasks(status="backlog", limit=_NAMED)
            reviews = await manager.list_tasks(status="in_review", limit=_NAMED)
            failed = await manager.list_tasks(failed=True, limit=_NAMED)
            # A Task that asks a person is in review, so with none in review there is nothing to read.
            asking = await manager.list_tasks(needs_input=True, limit=_NAMED) if reviews[1] else ([], 0)
            if asking[1]:
                reviews = await manager.list_tasks(status="in_review", needs_input=False, limit=_NAMED)
            projects: Optional[_Listing] = None
            try:
                if authority is not None:
                    await authority.arequire("projects", "read")
                projects = await manager.list_projects(status="proposed", limit=_NAMED)
            except PermissionError:
                pass
            return _note(proposals, reviews, failed, projects, asking)
        except (PermissionError, NotImplementedError, MigrationRequiredError):
            return None
        except Exception as exc:
            log_warning(f"What needs attention is unavailable for this run: {exc}")
            return None
