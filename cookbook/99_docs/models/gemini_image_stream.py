"""Save the first image returned in a Gemini response stream."""

from mimetypes import guess_extension
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.run.agent import RunContentEvent, RunErrorEvent

if __name__ == "__main__":
    from agno.models.google import Gemini

    agent = Agent(
        model=Gemini(id="gemini-3.1-flash-image", response_modalities=["TEXT", "IMAGE"])
    )
    events = agent.run(
        "Draw a watercolor of a cat in a willow tree and suggest a title.",
        stream=True,
    )

    image = None
    for event in events:
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        if isinstance(event, RunContentEvent):
            if event.content:
                print(event.content, end="", flush=True)
            if image is None and event.image and event.image.content:
                image = event.image

    if not image or not image.content:
        raise RuntimeError("Gemini returned no image.")

    suffix = guess_extension(image.mime_type or "image/png") or ".bin"
    with NamedTemporaryFile(prefix="willow-", suffix=suffix, delete=False) as output:
        output.write(image.content)
    print("\nSaved to", output.name)
