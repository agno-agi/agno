"""Stream a read-only wiki search through AgentOS on http://127.0.0.1:7777."""

from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.wiki import FileSystemBackend, WikiContextProvider
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    """Give each server its own wiki for the lifetime of the app."""
    directory = TemporaryDirectory()
    root = Path(directory.name)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with directory:
            (root / "architecture.md").write_text(
                "# Architecture\n\nReact calls a FastAPI service backed by PostgreSQL.\n",
                encoding="utf-8",
            )
            (root / "deployment.md").write_text(
                "# Deployment\n\nGitHub Actions deploys Helm charts to Kubernetes.\n",
                encoding="utf-8",
            )
            yield

    wiki = WikiContextProvider(
        backend=FileSystemBackend(path=root),
        model=OpenAIResponses(id="gpt-6.1-terra"),
        write=False,
        stream_sub_agent_events=True,
    )
    agent = Agent(
        id="wiki-assistant",
        name="Wiki Assistant",
        model="openai:gpt-6.1-terra",
        tools=wiki.get_tools(),
        instructions=f"""\
{wiki.instructions()}
Look up each answer in the wiki and cite its page.
""",
    )
    return AgentOS(agents=[agent], lifespan=lifespan).get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
