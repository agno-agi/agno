"""Stream answers from separate architecture and operations wikis in AgentOS."""

from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.wiki import FileSystemBackend, WikiContextProvider
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    """Serve two read-only wikis on the same agent."""
    directory = TemporaryDirectory()
    arch_dir = Path(directory.name) / "architecture"
    ops_dir = Path(directory.name) / "operations"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with directory:
            arch_dir.mkdir()
            ops_dir.mkdir()
            (arch_dir / "overview.md").write_text(
                "# Architecture\n\nKong routes requests to the user service. "
                "The service runs on Kubernetes and stores user data in PostgreSQL.\n",
                encoding="utf-8",
            )
            (ops_dir / "oncall.md").write_text(
                "# On call\n\nIf the user service slows down, check Grafana "
                "for database latency and Argo CD for recent deployments.\n",
                encoding="utf-8",
            )
            yield

    arch = WikiContextProvider(
        id="arch",
        name="Architecture",
        stream_sub_agent_events=True,
        backend=FileSystemBackend(path=arch_dir),
        model=OpenAIResponses(id="gpt-6.1-terra"),
        write=False,
    )
    ops = WikiContextProvider(
        id="ops",
        name="Operations",
        stream_sub_agent_events=True,
        backend=FileSystemBackend(path=ops_dir),
        model=OpenAIResponses(id="gpt-6.1-terra"),
        write=False,
    )
    agent = Agent(
        id="platform-assistant",
        name="Platform Assistant",
        model="openai:gpt-6.1-terra",
        tools=[*arch.get_tools(), *ops.get_tools()],
        instructions="""\
Use query_arch for system design and query_ops for incident response.
When a question spans both areas, call both tools and cite the source pages.
""",
    )
    return AgentOS(agents=[agent], lifespan=lifespan).get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
