"""Verify the S3 upload before asking about the image in a second turn."""

from os import environ
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.media import Image
from agno.media.storage import S3MediaStorage
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    session_id = uuid4().hex
    storage = S3MediaStorage(
        bucket=environ["MEDIA_S3_BUCKET"],
        region=environ.get("AWS_REGION"),
        prefix=f"cookbook/media/{session_id}/",
    )
    db = SqliteDb(db_file="tmp/storage/media.db")

    sample = (
        Path(__file__).resolve().parents[1] / "04_workflows/assets/step_io_flow.png"
    )
    image_path = Path(environ.get("MEDIA_IMAGE_PATH", sample))

    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        db=db,
        media_storage=storage,
        add_history_to_context=True,
    )
    data = image_path.read_bytes()
    first = agent.run(
        "Describe the diagram.",
        session_id=session_id,
        images=[Image(content=data, mime_type="image/png", format="png")],
    )
    first.raise_for_status()
    print(first.content)
    saved = db.get_session(session_id=session_id, session_type=SessionType.AGENT)
    if (
        not saved
        or not saved.runs
        or not saved.runs[0].input
        or not saved.runs[0].input.images
    ):
        raise RuntimeError("The image was not saved.")
    ref = saved.runs[0].input.images[0].media_reference
    if not ref or storage.download(ref.storage_key) != data:
        raise RuntimeError("Could not verify the stored image.")
    print("Verified S3 key:", ref.storage_key)

    second = agent.run(
        "What is the first step shown in the diagram?", session_id=session_id
    )
    second.raise_for_status()
    print(second.content)
