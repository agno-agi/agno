"""Use llama3.2-vision to write a short story inspired by a restaurant receipt."""

from os import getenv
from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    if getenv("OLLAMA_API_KEY"):
        raise SystemExit("Unset OLLAMA_API_KEY for this local example.")

    from agno.models.ollama import Ollama

    agent = Agent(model=Ollama(host="http://localhost:11434", id="llama3.2-vision"))

    cookbook = Path(__file__).resolve().parents[3]
    receipt = cookbook / "11_knowledge/testing_resources/restaurant_invoice.png"
    agent.print_response(
        "Write a three-sentence story about the meal on this receipt.",
        images=[Image(filepath=receipt)],
        stream=True,
    )
