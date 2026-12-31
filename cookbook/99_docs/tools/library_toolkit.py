"""Use the same library toolkit in synchronous and asynchronous requests."""

import asyncio

from agno.agent import Agent
from agno.tools import Toolkit


class LibraryTools(Toolkit):
    def __init__(self, copies: dict[str, int]):
        self.copies = copies
        super().__init__(
            name="library",
            tools=[self.list_books, self.count_copies],
            async_tools=[(self.acount_copies, "count_copies")],
        )

    def list_books(self) -> list[str]:
        """List the titles in the catalog."""
        return sorted(self.copies)

    def count_copies(self, title: str) -> int:
        """Count the available copies of a book."""
        print("Using the synchronous lookup")
        return self.copies.get(title, 0)

    async def acount_copies(self, title: str) -> int:
        """Count the available copies of a book without blocking the event loop."""
        print("Using the asynchronous lookup")
        return await asyncio.to_thread(self.copies.get, title, 0)


if __name__ == "__main__":
    library = LibraryTools({"The Secret Garden": 2, "Treasure Island": 0})
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[library],
        instructions="""\
Use list_books for catalog questions.
Use count_copies for questions about one title.
""",
    )
    agent.print_response(
        "How many copies of The Secret Garden are available?", stream=True
    )
    asyncio.run(
        agent.aprint_response("Can I borrow Treasure Island today?", stream=True)
    )
