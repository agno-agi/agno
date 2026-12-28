"""Generate a landscape, then edit the bytes from that same run."""

from mimetypes import guess_extension
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.media import Image
from agno.models.google import Gemini


def save_image(image: Image, label: str) -> None:
    if not image.content:
        raise RuntimeError("Gemini returned an empty image.")
    suffix = guess_extension(image.mime_type or "image/png") or ".bin"
    with NamedTemporaryFile(prefix=label, suffix=suffix, delete=False) as output:
        output.write(image.content)
    print(label, output.name)


if __name__ == "__main__":
    agent = Agent(
        model=Gemini(id="gemini-3.1-flash-image", response_modalities=["TEXT", "IMAGE"])
    )
    original = agent.run("Paint a watercolor of a cat in a willow tree.")
    original.raise_for_status()
    if not original.images:
        raise RuntimeError("Gemini returned no original image.")
    save_image(original.images[0], "original")

    edit = agent.run(
        "Add a rainbow to the sky. Preserve the cat and tree.",
        images=[original.images[0]],
    )
    edit.raise_for_status()
    if not edit.images:
        raise RuntimeError("Gemini returned no edited image.")
    save_image(edit.images[0], "edited")
