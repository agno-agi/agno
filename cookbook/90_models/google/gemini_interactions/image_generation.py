"""Request text and images, saving each returned image to a new file."""

from mimetypes import guess_extension
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    agent = Agent(
        model=GeminiInteractions(
            id="gemini-3.1-flash-image-preview",
            response_modalities=["text", "image"],
        ),
    )
    result = agent.run("Generate an image of a sunset over mountains")
    result.raise_for_status()
    if result.content:
        print(result.content)
    if not result.images:
        print("No images returned.")
    for image in result.images or []:
        data = image.get_content_bytes()
        if not data:
            raise ValueError("The image was empty.")
        suffix = guess_extension(image.mime_type or "") or ".bin"
        with NamedTemporaryFile(
            dir=".", prefix="sunset-", suffix=suffix, delete=False
        ) as output:
            output.write(data)
        print(f"Saved image to {output.name}")
