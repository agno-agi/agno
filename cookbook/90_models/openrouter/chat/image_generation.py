"""Request text and an image, then save the illustration to a new file."""

from mimetypes import guess_extension
from tempfile import NamedTemporaryFile

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.openrouter import OpenRouter

    agent = Agent(
        model=OpenRouter(
            id="google/gemini-2.5-flash-image", modalities=["image", "text"]
        )
    )
    response = agent.run(
        "Draw a watercolor illustration of a cat in a willow tree "
        "and write a one-sentence caption."
    )
    response.raise_for_status()
    if response.content:
        print(response.content)
    image = response.images[0] if response.images else None
    if not image or not image.content:
        raise RuntimeError("The model returned no image.")

    suffix = guess_extension(image.mime_type or "application/octet-stream") or ".bin"
    with NamedTemporaryFile(prefix="willow-", suffix=suffix, delete=False) as output:
        output.write(image.content)
    print("Saved to", output.name)
