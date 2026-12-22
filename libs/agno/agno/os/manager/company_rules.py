"""The company's rules, as they are put in Super Agent's instructions.

The company's rules are one wiki page, rules.md. Its text is part of Super Agent's instructions on
every run, so Super Agent has the rules for every message and reads no page to find them. A page
that was read and is missing, empty or only whitespace means the company has no written rules, and
nothing is said of rules.

The rules are text people wrote. Every line of them is sent with a mark in front of it, so no line
starts where a line of the instructions starts.

A read that fails, or that cannot run, is not "no rules": Super Agent is told the rules could not be
read. A caller who may not read the wiki is not shown them, and Super Agent is told that.

The cost is one read of rules.md for each run. It is not a model call. The first read also checks
that the file table is there.
"""

import asyncio
from typing import Any, List, Optional

from agno.db.base import AsyncBaseDb
from agno.run.authorization import _caller_authorization
from agno.utils.log import log_warning

_RULES_HEADER = "Company rules (wiki/rules.md):"
# In front of every line of the rules.
RULES_MARK = ">"
# The one page the rules are kept in.
_RULES_PAGE = "rules.md"
# The rules are sent up to this many characters, ending at the end of a line. The page itself can be longer.
RULES_CHARS = 5_000
_CONTINUE = "The rules continue: read wiki/rules.md for the rest before a step that needs them."
# Said in place of the rules when they could not be read, and when the caller may not read the wiki.
RULES_NOT_READ = (
    f"{_RULES_HEADER} the rules could not be read for this run. Read wiki/rules.md before a step that needs them."
)
RULES_NOT_SHOWN = (
    f"{_RULES_HEADER} this person may not read the company wiki, so its rules are not shown here. "
    "Do not state or guess them."
)


def _rules(text: Optional[str]) -> Optional[str]:
    """The rules as they are sent, or None when the page is missing, empty or only whitespace."""
    if not text or not text.strip():
        return None
    # splitlines ends a line at every character Python counts as a line boundary, so none of them
    # starts an unmarked line. A line counts with its ending as the page holds it, so a Windows
    # line ending is two characters and a page longer than the limit is always cut.
    lines = text.splitlines(keepends=True)
    shown: List[str] = []
    used = 0
    for kept in lines:
        if used + len(kept) > RULES_CHARS:
            break
        line = kept.splitlines()[0] if kept.splitlines() else ""
        shown.append(f"{RULES_MARK} {line}" if line else RULES_MARK)
        used += len(kept)
    block = "\n".join([_RULES_HEADER, *shown])
    return f"{block}\n{_CONTINUE}" if len(shown) < len(lines) else block


class CompanyRules:
    """Reads the rules page for one run, under the caller's permission to read the wiki.

    db is the Company database. ``read`` and ``aread`` return what the instructions say of the rules:
    the rules, None when the page was read and holds none, or one sentence when they could not be
    read or the caller may not read the wiki.
    """

    def __init__(self, db: Any):
        self.db = db
        self._wiki: Any = None

    def _folder(self) -> Any:
        from agno.company.filesystem import company_folder

        # A store checks that its table is there on first use, which takes several queries. The store
        # of a synchronous database is kept, so each later run is the one read. An asynchronous
        # store is tied to the event loop it was first used on, and is opened for each read.
        if isinstance(self.db, AsyncBaseDb):
            return company_folder(self.db, "wiki")
        if self._wiki is None:
            self._wiki = company_folder(self.db, "wiki")
        return self._wiki

    def read(self, run_context: Any) -> Optional[str]:
        # A synchronous run cannot read an asynchronous database.
        if isinstance(self.db, AsyncBaseDb):
            return RULES_NOT_READ
        try:
            authority = _caller_authorization(run_context)
            if authority is not None:
                authority.require("wiki", "read")
            return _rules(self._folder().read(_RULES_PAGE))
        except PermissionError:
            return RULES_NOT_SHOWN
        except Exception as exc:
            log_warning(f"Company rules unavailable for this run: {exc}")
            return RULES_NOT_READ

    async def aread(self, run_context: Any) -> Optional[str]:
        try:
            authority = _caller_authorization(run_context)
            if authority is not None:
                await authority.arequire("wiki", "read")
            if isinstance(self.db, AsyncBaseDb):
                return _rules(await self._folder().aread(_RULES_PAGE))
            return _rules(await asyncio.to_thread(lambda: self._folder().read(_RULES_PAGE)))
        except PermissionError:
            return RULES_NOT_SHOWN
        except Exception as exc:
            log_warning(f"Company rules unavailable for this run: {exc}")
            return RULES_NOT_READ
