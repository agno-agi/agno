"""Use Gemini and the OpenAI speech tool to save a spoken announcement."""

from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.models.google import Gemini
from agno.tools.openai import OpenAITools

if __name__ == "__main__":
    agent = Agent(
        model=Gemini(id="gemini-2.5-pro"),
        tools=[
            OpenAITools(
                enable_transcription=False,
                stop_after_tool_call_tools=["generate_speech"],
                enable_image_generation=False,
                enable_speech_generation=True,
            )
        ],
        tool_call_limit=1,
    )
    response = agent.run(
        'Read this announcement aloud with the speech tool. "The library will close in fifteen minutes."'
    )
    response.raise_for_status()
    if not response.audio or not response.audio[0].content:
        raise RuntimeError(response.content or "The model returned no MP3 data.")

    with NamedTemporaryFile(prefix="agno-", suffix=".mp3", delete=False) as output:
        output.write(response.audio[0].content)
    print("Saved to", output.name)
