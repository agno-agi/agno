"""Call a Gemini image tool on Vertex AI from OpenAI Responses."""

from mimetypes import guess_extension
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools import ToolResult, tool

if __name__ == "__main__":
    from agno.models.google import Gemini

    illustrator = Agent(
        model=Gemini(
            id="gemini-3.1-flash-image",
            vertexai=True,
            response_modalities=["TEXT", "IMAGE"],
        )
    )

    @tool(stop_after_tool_call=True)
    def generate_image(prompt: str) -> ToolResult:
        """Create an illustration from a visual description."""
        result = illustrator.run(prompt)
        result.raise_for_status()
        return ToolResult(content="Image request complete.", images=result.images)

    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", parallel_tool_calls=False),
        tools=[generate_image],
        tool_choice="required",
    )
    run = agent.run("Create an illustration of a whale breaching in a Norwegian fjord.")
    run.raise_for_status()
    if not run.images:
        raise RuntimeError("Gemini returned no images.")

    for image in run.images:
        if not image.content:
            raise RuntimeError("Gemini returned an empty image.")
        suffix = guess_extension(image.mime_type or "image/png") or ".bin"
        with NamedTemporaryFile(
            prefix="gemini-", suffix=suffix, delete=False
        ) as output:
            output.write(image.content)
        print("Saved to", output.name)
