"""Send a short local audio file to Gemini as an inline attachment.

For a separate upload with a reusable file ID, see audio_input_file_upload.py.
"""

from pathlib import Path

from agno.agent import Agent
from agno.media import File
from agno.models.google import Gemini

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    audio_path = cookbook / "11_knowledge/testing_resources/agno_description.mp3"

    agent = Agent(model=Gemini(id="gemini-3.7-flash"))

    agent.print_response(
        "Transcribe this recording and summarize the main idea in one sentence.",
        files=[File(filepath=audio_path)],
        stream=True,
    )
