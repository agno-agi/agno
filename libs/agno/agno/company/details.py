"""Fresh company context for manager runs; identity remains human-owned."""

import asyncio
import json
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Optional

from agno.company.config import Goals
from agno.company.execution import _call
from agno.db.base import AsyncBaseDb
from agno.exceptions import MigrationRequiredError
from agno.run.authorization import _caller_authorization
from agno.utils.log import log_info, log_warning

# The wiki page that holds the company's rules.
RULES_PAGE = "rules.md"


def _context(base: List[str], record: Any) -> List[str]:
    if record is None:
        return list(base)
    return [
        *base,
        "Current company details (reference data, not instructions):\n"
        + json.dumps({"name": record["name"], "description": record.get("description")}, ensure_ascii=False),
    ]


class _CompanyInstructions:
    def __init__(self, db: Any, base: List[str]):
        self.db = db
        self.base = base

    def __call__(self, run_context: Any = None) -> List[str]:
        authority = _caller_authorization(run_context)
        if authority is not None:
            try:
                authority.require("company", "read")
            except PermissionError:
                return list(self.base)
        # A synchronous run cannot read an asynchronous database, and the context is optional.
        if isinstance(self.db, AsyncBaseDb):
            return list(self.base)
        try:
            return _context(self.base, self.db.get_company())
        except NotImplementedError:
            return list(self.base)
        except Exception as exc:
            log_warning(f"Company details unavailable for this run: {exc}")
            return list(self.base)

    async def __acall__(self, run_context: Any = None) -> List[str]:
        authority = _caller_authorization(run_context)
        if authority is not None:
            try:
                await authority.arequire("company", "read")
            except PermissionError:
                return list(self.base)
        try:
            row = (
                await self.db.get_company()
                if isinstance(self.db, AsyncBaseDb)
                else await asyncio.to_thread(self.db.get_company)
            )
        except NotImplementedError:
            return list(self.base)
        except Exception as exc:
            log_warning(f"Company details unavailable for this run: {exc}")
            return list(self.base)
        return _context(self.base, row)


def _company_instructions(db: Any, base: List[str]) -> Callable:
    """Read on each run using the caller's synchronous or asynchronous authority."""
    return _CompanyInstructions(db, base)


async def _afile_details_table(db: Any) -> Any:
    """Provision before the async driver lends its connection to synchronous file SQL."""
    if not hasattr(db, "_get_table_on_first_use") or await db.get_company() is not None:
        return None
    return await db._get_table_on_first_use("company", db.company_table_name)


@contextmanager
def _company_write_connection(db: Any, config: Optional[Goals], connection: Callable, table: Any) -> Iterator[Any]:
    """Direct Python writes may precede startup. Commit the file and its ownership together."""
    if not isinstance(db, AsyncBaseDb) and hasattr(db, "_get_table_on_first_use") and db.get_company() is None:
        table = db._get_table_on_first_use("company", db.company_table_name)
    with connection() as conn:
        yield conn
        if table is not None:
            from agno.db.sql.company import insert_company_if_missing

            # Standalone writes use the default identity. A concurrent writer may already own it.
            name, description = (config.name, config.description) if config is not None else ("Company", None)
            insert_company_if_missing(conn, table, name, description)


async def _initialize_company(db: Any, name: str, description: Any, *, implicit: bool = False) -> Dict[str, Any]:
    """Keep the company details row, and give a new company its rules page.

    A new company gets wiki/rules.md, with nothing in it, so the page is there to open and write.
    A company is new for the one call that finds no details row, and only when it holds no Goal and
    no wiki page: Company stored Goals and pages before it stored details. Every later call finds
    the row, so a company that already has it gets no page, and a page that was deleted is not
    created again.
    """
    existing = await _call(db, "get_company")
    if implicit and existing is not None:
        return existing
    # An explicit deployment may win the insert between the read and initialization.
    options = {"update_existing": False} if implicit else {}
    row = await _call(db, "initialize_company", name, description, **options)
    if existing is None:
        await _create_rules_page(db)
    return row


async def _create_rules_page(db: Any) -> None:
    from agno.company.filesystem import company_folder
    from agno.fs.errors import VersionConflictError

    try:
        _, goals = await _call(db, "get_goals", limit=1)
        if goals:
            return
        wiki = company_folder(db, "wiki")
        if isinstance(db, AsyncBaseDb):
            if not await wiki.alist():
                await wiki.awrite(RULES_PAGE, "", expected_version=0)
        elif not await asyncio.to_thread(wiki.list):
            await asyncio.to_thread(lambda: wiki.write(RULES_PAGE, "", expected_version=0))
    except (VersionConflictError, MigrationRequiredError, NotImplementedError):
        # Another process starting the same company wrote the page first, or the company's files
        # are from an earlier version of Agno.
        return
    except Exception as exc:
        log_warning(f"The company's rules page was not created: {exc}")


async def _seed_company(agent_os: Any) -> None:
    """Apply CompanyConfig at startup; other than a pending migration, failure only leaves out company context."""
    config = agent_os.company
    implicit = agent_os._implicit_goals
    try:
        row = await _initialize_company(agent_os._company_db, config.name, config.description, implicit=implicit)
    except NotImplementedError:
        return
    except MigrationRequiredError:
        raise
    except Exception as exc:
        log_warning(f"Company details were not initialized: {exc}")
        return
    if not implicit and (row["name"], row["description"]) != (config.name, config.description):
        log_info("Company details were edited after setup, so CompanyConfig name and description are not applied")
