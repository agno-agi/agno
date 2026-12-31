"""Save a short greeting using an existing Cartesia voice."""

from argparse import ArgumentParser
from os import environ
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.tools import tool
from agno.tools.function import ToolResult

if __name__ == "__main__":
    from agno.tools.cartesia import CartesiaTools

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--french",
        action="store_true",
        help="Translate the greeting before reading it.",
    )
    args = parser.parse_args()
    for key in ("CARTESIA_API_KEY", "CARTESIA_VOICE_ID", "OPENAI_API_KEY"):
        if not environ.get(key):
            parser.error(f"Set {key} before running this example.")

    voice = CartesiaTools(
        default_voice_id=environ["CARTESIA_VOICE_ID"],
        enable_list_voices=False,
    )

    # The caller chooses the voice. The model supplies just the words to read.
    @tool(stop_after_tool_call=True)
    def read_greeting(agent: Agent, transcript: str) -> ToolResult:
        """Read the greeting in the configured voice."""
        return voice.text_to_speech(agent=agent, transcript=transcript)

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[read_greeting],
        tool_call_limit=1,
        send_media_to_model=False,
        instructions="Use read_greeting once with only the requested greeting.",
    )
    request = "Translate into French and read" if args.french else "Read in English"
    result = agent.run(f"{request}: Welcome to the workshop.")
    result.raise_for_status()
    if not result.audio or not result.audio[0].content:
        raise SystemExit(
            "No audio returned. Check voice access and the model response."
        )
    with NamedTemporaryFile(suffix=".mp3", delete=False) as output:
        output.write(result.audio[0].content)
    print("Saved to", output.name)
