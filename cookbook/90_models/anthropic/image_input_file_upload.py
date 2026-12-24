"""Use a temporary Anthropic file ID to analyze an image."""

from pathlib import Path

from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.models.message import Message

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[2]
    path = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"

    model = Claude(id="claude-sonnet-4-6", betas=["files-api-2025-04-14"])
    agent = Agent(model=model)
    files = model.get_client().beta.files
    uploaded = files.upload(file=path)
    try:
        reply = agent.run(
            Message(
                role="user",
                content=[
                    {
                        "type": "image",
                        "source": {"type": "file", "file_id": uploaded.id},
                    },
                    {
                        "type": "text",
                        "text": "List the items and prices on this receipt. What total did the customer pay?",
                    },
                ],
            )
        )
        reply.raise_for_status()
        print(reply.content)
    finally:
        files.delete(uploaded.id)
