"""Write a story about a local picture and save a spoken version as a WAV file."""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.media import Image
from agno.tools.openai import OpenAITools

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, help="A local JPEG or PNG.")
    path = parser.parse_args().image or (
        Path(__file__).resolve().parents[2]
        / "11_knowledge/assets/restaurant_invoice.jpeg"
    )
    if (
        not path.is_file()
        or not path.stat().st_size
        or path.suffix.lower() not in {".jpg", ".jpeg", ".png"}
    ):
        parser.error("Provide an existing, nonempty JPEG or PNG file.")

    writer = Agent(model="openai:gpt-6.1-terra")
    story = writer.run(
        "Write a three-sentence mystery inspired by one detail in this picture.",
        images=[Image(filepath=path)],
    )
    story.raise_for_status()
    if not isinstance(story.content, str) or not story.content.strip():
        raise SystemExit("No story returned.")
    print(story.content)

    narrator = OpenAITools(text_to_speech_format="wav")
    result = narrator.generate_speech(agent=writer, text_input=story.content)
    if not result.audios or not result.audios[0].content:
        raise SystemExit("Narration returned no audio.")

    with NamedTemporaryFile(prefix="story-", suffix=".wav", delete=False) as output:
        output.write(result.audios[0].content)
    print("Saved narration to", output.name)
