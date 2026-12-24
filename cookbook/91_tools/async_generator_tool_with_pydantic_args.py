"""Watch a search tool report progress as it reads a typed request."""

import asyncio
from argparse import ArgumentParser
from dataclasses import dataclass

from agno.agent import Agent
from agno.run.agent import CustomEvent, RunContentEvent, RunErrorEvent
from agno.tools import Toolkit
from pydantic import BaseModel, Field

BOOKS = ["Starting a balcony garden", "The city garden", "A guide to sourdough"]


class SearchParams(BaseModel):
    query: str
    limit: int = Field(ge=1, le=3)


@dataclass
class SearchProgress(CustomEvent):
    message: str = ""


def find_books(params: SearchParams) -> list[str]:
    return [title for title in BOOKS if params.query.casefold() in title.casefold()][
        : params.limit
    ]


class LibraryTools(Toolkit):
    def __init__(self):
        super().__init__(
            name="library", tools=[self.async_search, self.sync_search, self.search]
        )

    async def async_search(self, params: SearchParams):
        """Search the library with an asynchronous progress event."""
        yield SearchProgress(message=f"Looking for {params.query} asynchronously")
        await asyncio.sleep(0)
        yield find_books(params)

    def sync_search(self, params: SearchParams):
        """Search the library with a synchronous progress event."""
        yield SearchProgress(message=f"Looking for {params.query} synchronously")
        yield find_books(params)

    async def search(self, params: SearchParams) -> list[str]:
        """Search without emitting progress."""
        return find_books(params)


async def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tool",
        choices=["async_search", "sync_search", "search"],
        default="async_search",
    )
    args = parser.parse_args()
    agent = Agent(model="openai:gpt-6.1-terra", tools=[LibraryTools()])
    async for event in agent.arun(
        f"Use {args.tool} to find up to two titles containing 'garden'. List the books.",
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, SearchProgress):
            print(event.message)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        elif isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
    print()


if __name__ == "__main__":
    asyncio.run(main())
