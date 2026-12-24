"""Send a short local video file to Gemini as an inline attachment.

For a separate upload with a reusable file ID, see video_input_file_upload.py.
"""

from pathlib import Path

from agno.agent import Agent
from agno.media import File
from agno.models.google import Gemini

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    video_path = cookbook / "07_knowledge/testing_resources/agno_description.mp4"

    agent = Agent(model=Gemini(id="gemini-3.7-flash"))

    agent.print_response(
        "Summarize this video and give the timestamp of one key moment.",
        files=[File(filepath=video_path)],
        stream=True,
    )
