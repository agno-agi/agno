"""Attach formatting guidance to a standalone tool and two toolkit methods."""

from agno.agent import Agent
from agno.tools import Toolkit, tool


@tool(instructions="Report the difference as seats still available.")
def subtract(a: int, b: int) -> int:
    """Subtract occupied seats from the total."""
    return a - b


class SeatingTools(Toolkit):
    def __init__(self):
        super().__init__(name="seating", tools=[self.multiply, self.add])

    @tool(
        instructions="Include the number of rows and seats per row when reporting capacity."
    )
    def multiply(self, rows: int, seats_per_row: int) -> int:
        """Calculate the capacity of a room."""
        return rows * seats_per_row

    @tool(instructions="Include both guest groups when reporting the number attending.")
    def add(self, adults: int, children: int) -> int:
        """Count the guests."""
        return adults + children


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[subtract, SeatingTools()],
    )
    agent.print_response(
        "Use the tools to check a room with 6 rows of 8 seats. "
        "We expect 30 adults and 11 children. How many seats are left?",
        stream=True,
    )
