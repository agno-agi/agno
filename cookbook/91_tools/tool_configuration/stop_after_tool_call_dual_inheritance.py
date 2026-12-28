"""Return a view change directly from a toolkit that inherits display settings."""

from agno.agent import Agent
from agno.tools import Toolkit


class DisplaySettings:
    def __init__(self, view: str):
        self.view = view


class DisplayTools(Toolkit, DisplaySettings):
    def __init__(self, view: str):
        DisplaySettings.__init__(self, view)
        Toolkit.__init__(
            self,
            name="display",
            tools=[self.current_view, self.switch_to_list],
            stop_after_tool_call_tools=["switch_to_list"],
        )

    def current_view(self) -> str:
        """Return the current display mode."""
        return self.view

    def switch_to_list(self) -> str:
        """Show the results as a list."""
        self.view = "list"
        return "Showing results as a list."


if __name__ == "__main__":
    display = DisplayTools(view="grid")
    agent = Agent(model="openai:gpt-6.1-terra", tools=[display])
    print("Before:", display.view)
    agent.print_response("Switch the results to list view.")
    print("After:", display.view)
