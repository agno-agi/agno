"""Use the OpenAI image tool to save an original illustration."""

from mimetypes import guess_extension
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.openai import OpenAITools

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", parallel_tool_calls=False),
        tools=[
            OpenAITools(
                enable_transcription=False,
                stop_after_tool_call_tools=["generate_image"],
                enable_speech_generation=False,
                image_model="gpt-image-2.6-flare",
            )
        ],
        tool_choice="required",
    )
    response = agent.run(
        "Generate a watercolor illustration of an empty coffee shop at sunrise."
    )
    response.raise_for_status()
    if not response.images or not response.images[0].content:
        raise RuntimeError(response.content or "The model returned no image.")

    suffix = guess_extension(response.images[0].mime_type or "image/png") or ".bin"
    with NamedTemporaryFile(prefix="agno-", suffix=suffix, delete=False) as output:
        output.write(response.images[0].content)
    print("Saved to", output.name)
