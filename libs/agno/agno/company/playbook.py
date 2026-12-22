"""The company wiki and each Goal's pages: folders of the Company file system."""

from typing import Any, Dict, Optional

from agno.company.config import GoalsConfig
from agno.company.filesystem import company_folder, folder_name
from agno.context.wiki.backend import DurableWikiBackend
from agno.context.wiki.provider import WikiContextProvider
from agno.fs._paths import normalize_path


def _wiki(
    db: Any, goal: Optional[Dict[str, Any]] = None, *, config: Optional[GoalsConfig] = None
) -> WikiContextProvider:
    filesystem = company_folder(db, "wiki" if goal is None else f"goals/{folder_name(goal['id'])}", config=config)
    return WikiContextProvider(
        id="company-wiki" if goal is None else f"goal-{goal['id']}-wiki",
        name="Company playbook" if goal is None else f"{goal['name']} playbook",
        backend=DurableWikiBackend(filesystem),
        write=False,
    )


class PageNotFound(LookupError):
    """The page is not in the folder. Its Goal, when it has one, exists."""


def _page_path(path: str) -> str:
    normalized = normalize_path(path)
    if normalized != path or not normalized.endswith(".md"):
        raise ValueError("Wiki paths must be normalized relative Markdown paths")
    return normalized


def _require_goal_scope(record: Dict[str, Any]) -> None:
    """Keep a Routine's authority on its own Goal; Company writes are not owner-scoped."""
    from agno.company.routines import _require_routine_goal

    goal_id = record.get("goal_id") or record.get("id")
    _require_routine_goal(goal_id, company_wide=goal_id is None)
