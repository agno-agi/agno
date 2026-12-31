"""Serve a local wiki and code search, with optional Git and Notion backends."""

from contextlib import AsyncExitStack, asynccontextmanager
from os import getenv
from pathlib import Path

from _db import get_db
from agents._code_search import code_search, code_search_provider
from agents._git_wiki import git_wiki, git_wiki_provider
from agents._local_wiki import local_wiki, local_wiki_provider
from agents._notion_wiki import notion_wiki, notion_wiki_provider
from agno.os import AgentOS


# Providers start lazily. Close every active session on shutdown.
@asynccontextmanager
async def lifespan(app):
    async with AsyncExitStack() as stack:
        for provider in (
            local_wiki_provider,
            code_search_provider,
            git_wiki_provider,
            notion_wiki_provider,
        ):
            if provider is not None:
                stack.push_async_callback(provider.aclose)
        yield


agent_os = AgentOS(
    name="Demo AgentOS",
    agents=[
        agent
        for agent in (local_wiki, code_search, git_wiki, notion_wiki)
        if agent is not None
    ],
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
