"""Retrieve an image from the agent's most recent run and save a local copy."""

from mimetypes import guess_extension
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses
from agno.tools.openai import OpenAITools

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", parallel_tool_calls=False),
        db=InMemoryDb(),
        tools=[
            OpenAITools(
                enable_transcription=False,
                enable_speech_generation=False,
                stop_after_tool_call_tools=["generate_image"],
            )
        ],
        tool_choice="required",
    )
    result = agent.run(
        "Generate a watercolor of a Siamese cat sleeping in a sunny window."
    )
    result.raise_for_status()

    # The in-memory database keeps the image available after the run ends.
    saved = agent.get_last_run_output()
    image = saved.images[0] if saved and saved.images else None
    if not image or not image.content:
        raise RuntimeError("No image bytes found in the last run.")

    suffix = guess_extension(image.mime_type or "image/png") or ".bin"
    with NamedTemporaryFile(prefix="cat-", suffix=suffix, delete=False) as output:
        output.write(image.content)
    print(f"Image saved to {output.name}")
