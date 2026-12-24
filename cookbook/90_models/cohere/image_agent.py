"""Load a public bridge photo and ask Cohere for two visual clues."""

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    from agno.models.cohere import Cohere

    photo = Image(
        url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
    )
    # Load the photo before the model call so a failed fetch stops the example.
    content = photo.get_content_bytes()
    if not content or not content.startswith(b"\xff\xd8\xff"):
        raise ValueError("Expected a JPEG photo of the bridge.")

    agent = Agent(model=Cohere(id="command-a-vision-07-2025"))
    agent.print_response(
        "Which bridge is this? Point out two visible clues that support your answer.",
        images=[Image(content=content, format="jpeg", mime_type="image/jpeg")],
        stream=True,
    )
