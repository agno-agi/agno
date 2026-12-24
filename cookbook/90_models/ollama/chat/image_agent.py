"""Use llama3.2-vision to write a short story inspired by a restaurant receipt."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Image
from agno.models.ollama import Ollama

agent = Agent(model=Ollama(id="llama3.2-vision"))

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    receipt = cookbook / "07_knowledge/testing_resources/restaurant_invoice.png"
    agent.print_response(
        "Write a three-sentence story about the meal on this receipt.",
        images=[Image(filepath=receipt)],
        stream=True,
    )
