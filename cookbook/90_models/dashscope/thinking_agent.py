"""Use visual reasoning to reconcile the total on a receipt."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    from agno.models.dashscope import DashScope

    cookbook = Path(__file__).resolve().parents[2]
    image_path = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"

    agent = Agent(model=DashScope(id="qvq-max", enable_thinking=True))

    agent.print_response(
        "Add up the line items. Can you reconcile that sum with the printed total? Explain any difference.",
        images=[Image(filepath=image_path)],
        stream=True,
    )
