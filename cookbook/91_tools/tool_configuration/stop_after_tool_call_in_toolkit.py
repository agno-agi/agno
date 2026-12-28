"""Stop after a reservation while letting availability checks continue."""

from agno.agent import Agent
from agno.tools import Toolkit


class WorkshopTools(Toolkit):
    def __init__(self):
        self.seats = 8
        super().__init__(
            name="workshop",
            tools=[self.available_seats, self.reserve_seat],
            stop_after_tool_call_tools=["reserve_seat"],
        )

    def available_seats(self) -> int:
        """Return the number of seats left in the sample workshop."""
        return self.seats

    def reserve_seat(self) -> str:
        """Reserve one seat for this demo."""
        if not self.seats:
            return "The workshop is full."
        self.seats -= 1
        return f"Seat reserved. {self.seats} seats left."


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[WorkshopTools()],
        instructions="""\
Check availability before booking.
If space is available, reserve one seat.
""",
    )
    agent.print_response("Please book one place in the workshop.")
