"""Choose a Gemini voice and save a short spoken greeting as a WAV file."""

from argparse import ArgumentParser
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.models.google import Gemini
from agno.utils.audio import pcm_to_wav_bytes

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--voice", default="Kore", help="Gemini voice name")
    args = parser.parse_args()
    agent = Agent(
        model=Gemini(
            id="gemini-2.5-flash-preview-tts",
            response_modalities=["AUDIO"],
            speech_config={
                "voice_config": {"prebuilt_voice_config": {"voice_name": args.voice}}
            },
        )
    )
    run = agent.run(
        'Say warmly, "Welcome to the library. The exhibition starts at noon."'
    )
    run.raise_for_status()
    if not run.response_audio or not run.response_audio.content:
        raise RuntimeError("Gemini returned no audio.")

    wav = pcm_to_wav_bytes(run.response_audio.content)
    with NamedTemporaryFile(prefix="greeting-", suffix=".wav", delete=False) as output:
        output.write(wav)
    print("Saved to", output.name)
