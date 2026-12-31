"""Save one short line of speech from ElevenLabs as a new MP3."""

from os import getenv
from tempfile import NamedTemporaryFile

from agno.agent import Agent

if __name__ == "__main__":
    if not getenv("ELEVEN_LABS_API_KEY"):
        raise SystemExit("Set ELEVEN_LABS_API_KEY for ElevenLabs.")

    from agno.tools.eleven_labs import ElevenLabsTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            ElevenLabsTools(
                enable_get_voices=False,
                enable_generate_sound_effect=False,
                stop_after_tool_call_tools=["text_to_speech"],
            )
        ],
        tool_choice="required",
        tool_call_limit=1,
    )

    result = agent.run(
        "Read this sentence exactly as written. The French Revolution began in 1789."
    )
    result.raise_for_status()
    if not result.audio or not result.audio[0].content:
        raise SystemExit("No speech returned. Check your ElevenLabs account and voice.")

    with NamedTemporaryFile(prefix="history-", suffix=".mp3", delete=False) as output:
        output.write(result.audio[0].content)
    print("Saved speech to", output.name)
