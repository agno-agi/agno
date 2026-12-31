"""Save a short greeting in Gemini's Kore voice to a new WAV file."""

from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.models.google import Gemini
from agno.utils.audio import pcm_to_wav_bytes

if __name__ == "__main__":
    agent = Agent(
        model=Gemini(
            id="gemini-2.5-flash-preview-tts",
            response_modalities=["AUDIO"],
            speech_config={
                "voice_config": {"prebuilt_voice_config": {"voice_name": "Kore"}}
            },
        )
    )
    response = agent.run('Say cheerfully, "Have a wonderful day!"')
    response.raise_for_status()
    if not response.response_audio or not response.response_audio.content:
        raise RuntimeError("Gemini returned no audio.")

    wav = pcm_to_wav_bytes(response.response_audio.content)
    with NamedTemporaryFile(prefix="greeting-", suffix=".wav", delete=False) as output:
        output.write(wav)
    print("Saved to", output.name)
