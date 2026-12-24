"""Compare file extension detection and an explicit image MIME type.

Each example sends the same sample receipt to OpenAI.
"""

from pathlib import Path

from agno.agent import Agent
from agno.media import Image
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    receipt = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"
    agent = Agent(model=OpenAIResponses(id="gpt-5.6-luna"))
    question = "List the receipt items and the total price."

    for label, image in (
        ("From the filename", Image(filepath=receipt)),
        ("Explicit MIME type", Image(filepath=receipt, mime_type="image/jpeg")),
    ):
        response = agent.run(question, images=[image])
        response.raise_for_status()
        print(label)
        print(response.content)
