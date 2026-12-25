"""Give a local tool access to image attachments from successive turns."""

from pathlib import Path
from typing import Optional, Sequence

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import Image
from agno.tools import tool


@tool(stop_after_tool_call=True)
def list_attachments(images: Optional[Sequence[Image]] = None) -> str:
    """Report the formats and sizes of all available image attachments."""
    if not images:
        return "No images attached."
    details = [
        f"{image.mime_type}: {len(image.content)} bytes"
        for image in images
        if image.content
    ]
    return f"Attachments ({len(details)}): " + ", ".join(details)


if __name__ == "__main__":
    samples = Path(__file__).resolve().parents[2] / "11_knowledge/testing_resources"
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        tools=[list_attachments],
        tool_choice="required",
        send_media_to_model=False,
    )
    first = agent.run(
        "List the image attachments.",
        images=[
            Image(
                content=(samples / "restaurant_invoice.jpeg").read_bytes(),
                mime_type="image/jpeg",
            )
        ],
    )
    first.raise_for_status()
    print(first.content)

    second = agent.run(
        "List the attachments from both turns.",
        images=[
            Image(
                content=(samples / "restaurant_invoice.png").read_bytes(),
                mime_type="image/png",
            )
        ],
        session_id=first.session_id,
    )
    second.raise_for_status()
    print(second.content)
