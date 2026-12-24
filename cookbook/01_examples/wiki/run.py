"""Serve a local wiki and code search, with optional Git and Notion backends."""

from contextlib import asynccontextmanager
from os import getenv
from pathlib import Path

from _db import get_db
from agents._code_search import code_search, code_search_provider
from agents._git_wiki import git_wiki, git_wiki_provider
from agents._local_wiki import local_wiki, local_wiki_provider
from agents._notion_wiki import notion_wiki, notion_wiki_provider
from agno.os import AgentOS
from agno.utils.log import log_info


# ---------------------------------------------------------------------------
# Lifespan — close ContextProvider sessions on shutdown.
#
# `asetup()` is lazy on first query, so we don't pre-warm. `aclose()`
# on shutdown releases the underlying MCP sessions.
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app):  # type: ignore[no-untyped-def]
    log_info("AgentOS lifespan: startup")
    try:
        yield
    finally:
        log_info("AgentOS lifespan: shutdown — closing context providers")
        await local_wiki_provider.aclose()
        await code_search_provider.aclose()
        if git_wiki_provider is not None:
            await git_wiki_provider.aclose()
        if notion_wiki_provider is not None:
            await notion_wiki_provider.aclose()


# LocalWiki + CodeSearch are always on.
# GitWiki and NotionWiki are available when their backend credentials are set
_agents = [local_wiki, code_search]
if git_wiki is not None:
    _agents.append(git_wiki)
if notion_wiki is not None:
    _agents.append(notion_wiki)


agent_os = AgentOS(
    name="Demo AgentOS",
    agents=_agents,
    db=get_db(),
    config=str(Path(__file__).parent / "config.yaml"),
    tracing=True,
    scheduler=True,
    scheduler_base_url=f"http://127.0.0.1:{getenv('AGENT_OS_PORT', '7777')}",
    lifespan=lifespan,
)

app = agent_os.get_app()


if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
