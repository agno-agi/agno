"""Bind decorated methods to a toolkit and stream table announcements."""

from collections.abc import Iterator

from agno.agent import Agent
from agno.tools import Toolkit, tool


class WorkshopTools(Toolkit):
    def __init__(self, tables: int):
        self.tables = tables
        super().__init__(name="workshop", tools=[self.count_seats, self.open_tables])

    @tool()
    def count_seats(self, seats_per_table: int) -> int:
        """Count the available seats in the workshop."""
        return self.tables * seats_per_table

    @tool(stop_after_tool_call=True)
    def open_tables(self) -> Iterator[str]:
        """Announce each table as it opens."""
        for number in range(1, self.tables + 1):
            yield f"Table {number} is ready.\n"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[WorkshopTools(tables=3)],
    )
    agent.print_response(
        "Use count_seats to find the total with seven seats per table."
    )
    agent.print_response("Use open_tables to start the workshop.", stream=True)
