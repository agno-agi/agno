"""Ask three questions about a recording and save each spoken reply as a WAV file."""

from argparse import ArgumentParser
from base64 import b64decode
from pathlib import Path
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import Audio
from agno.models.openai import OpenAIChat

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, help="A short WAV recording of speech")
    recording = parser.parse_args().recording
    if not recording.is_file() or recording.suffix.lower() != ".wav":
        parser.error("Provide the path to a local WAV file.")

    clip = Audio(content=recording.read_bytes(), format="wav")
    agent = Agent(
        model=OpenAIChat(
            id="gpt-audio",
            modalities=["text", "audio"],
            audio={"voice": "alloy", "format": "wav"},
        ),
        db=InMemoryDb(),
        add_history_to_context=True,
        num_history_runs=3,
    )

    questions = [
        "What is the speaker's main point?",
        "Which detail from the recording supports that point?",
        "How would you explain that point in one short sentence?",
    ]
    for turn, question in enumerate(questions, start=1):
        # Only the first turn needs the recording. Follow-ups use the session history.
        reply = agent.run(question, audio=[clip] if turn == 1 else None)
        reply.raise_for_status()
        if not reply.response_audio or not reply.response_audio.content:
            raise RuntimeError(f"No audio returned for turn {turn}.")

        wav = b64decode(reply.response_audio.content, validate=True)
        with NamedTemporaryFile(
            prefix=f"turn-{turn}-", suffix=".wav", delete=False
        ) as output:
            output.write(wav)
        print(f"Turn {turn} saved to {output.name}")
