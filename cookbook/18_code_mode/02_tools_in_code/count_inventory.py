"""Call an inventory toolkit repeatedly in one Python cell."""

from agno.agent import Agent
from agno.tools import Toolkit
from agno.tools.code import CodeMode


class InventoryTools(Toolkit):
    """Look up parts in a small inventory."""

    _STOCK = {
        "widget": 42,
        "gasket": 7,
        "flange": 0,
        "bracket": 130,
        "coupling": 18,
    }

    def __init__(self):
        super().__init__(
            name="inventory_tools", tools=[self.stock_level, self.list_parts]
        )

    def stock_level(self, part: str) -> int:
        """Return the number of units in stock for one part."""
        return self._STOCK.get(part, 0)

    def list_parts(self) -> list[str]:
        """Return every part name we carry."""
        return sorted(self._STOCK)


if __name__ == "__main__":
    code = CodeMode(tools=[InventoryTools()])

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[code],
        instructions="""\
Get the parts with await inventory.list_parts().
Loop over them in the same cell and await inventory.stock_level(part) for each one.
""",
    )

    try:
        agent.print_response(
            "Which parts are out of stock? How many units do we have in total?",
            session_id="code-mode-tools",
            stream=True,
        )
    finally:
        code.shutdown()
