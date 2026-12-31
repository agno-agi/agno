"""Watch a parent agent and its wiki reader call tools during one streamed answer."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.wiki import FileSystemBackend, WikiContextProvider
from agno.models.openai import OpenAIResponses
from agno.run.agent import RunContentEvent, RunErrorEvent, ToolCallStartedEvent


async def main() -> None:
    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "architecture.md").write_text(
            "# Architecture\n\nThe React frontend calls a FastAPI service. "
            "The service stores data in PostgreSQL.\n",
            encoding="utf-8",
        )
        wiki = WikiContextProvider(
            backend=FileSystemBackend(path=root),
            model=OpenAIResponses(id="gpt-6.1-terra"),
            write=False,
            stream_sub_agent_events=True,
        )
        agent = Agent(
            name="Architecture Assistant",
            model="openai:gpt-6.1-terra",
            tools=wiki.get_tools(),
            instructions=wiki.instructions(),
        )

        async for event in agent.arun(
            "Use the wiki to list our three architecture tiers and cite the file.",
            stream=True,
            stream_events=True,
        ):
            if isinstance(event, RunErrorEvent):
                raise SystemExit(event.content or "The wiki query failed.")
            if isinstance(event, ToolCallStartedEvent) and event.tool:
                print(f"{event.agent_name} called {event.tool.tool_name}")
            elif isinstance(event, RunContentEvent) and not event.parent_run_id:
                # Print the final answer once, without repeating the reader's response.
                print(event.content or "", end="", flush=True)
        print()


if __name__ == "__main__":
    asyncio.run(main())
