"""Offer fixed choices in a toolkit method and a standalone tool."""

from typing import Literal

from agno.agent import Agent
from agno.tools import Toolkit


class PrintingTools(Toolkit):
    def __init__(self) -> None:
        super().__init__(name="printing", tools=[self.preview_print])

    def preview_print(
        self,
        paper: Literal["A4", "A3"],
        layout: Literal["portrait", "landscape"],
    ) -> str:
        """Preview a print job without sending it to a printer."""
        return f"Print preview on {paper} in {layout}."


def preview_binding(binding: Literal["stapled", "spiral"]) -> str:
    """Preview a binding option for the handout."""
    return f"Binding preview for a {binding} handout."


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[PrintingTools(), preview_binding],
    instructions="""\
Use the preview tools for the requested settings.
Ask for clarification if a choice is unavailable.
""",
)

if __name__ == "__main__":
    agent.print_response(
        "Preview an A4 handout in landscape with spiral binding.", stream=True
    )
