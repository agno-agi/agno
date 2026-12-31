"""Inspect the S3 reference for the image in a two-step caption workflow."""

from os import environ
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.media import Image
from agno.media.storage import S3MediaStorage
from agno.workflow import Workflow

if __name__ == "__main__":
    session_id = uuid4().hex
    storage = S3MediaStorage(
        bucket=environ["MEDIA_S3_BUCKET"],
        region=environ.get("AWS_REGION"),
        prefix=f"cookbook/media/{session_id}/",
    )
    db = SqliteDb(db_file="tmp/storage/media.db")

    sample = (
        Path(__file__).resolve().parents[2] / "04_workflows/assets/step_io_flow.png"
    )
    image_path = Path(environ.get("MEDIA_IMAGE_PATH", sample))

    describer = Agent(
        name="Describer",
        model="openai:gpt-6.1-terra",
        instructions="""\
Describe the attached diagram in two sentences.
Follow the arrows and keep the step names from the diagram.
""",
    )
    summarizer = Agent(
        name="Summarizer",
        model="openai:gpt-6.1-terra",
        instructions="""\
Rewrite the description as a short caption.
Return only the caption.
""",
    )
    workflow = Workflow(
        name="Diagram captions",
        db=db,
        media_storage=storage,
        store_media=True,
        steps=[describer, summarizer],
    )
    response = workflow.run(
        input="Describe this diagram and give it a caption.",
        session_id=session_id,
        images=[
            Image(content=image_path.read_bytes(), mime_type="image/png", format="png")
        ],
    )
    response.raise_for_status()
    print(response.content)

    saved = db.get_session(session_id=session_id, session_type=SessionType.WORKFLOW)
    if not saved or not saved.runs:
        raise RuntimeError("The workflow was not saved.")
    run = saved.runs[0]
    images = list(run.images or [])
    for step in run.step_executor_runs or []:
        if step.input:
            images.extend(step.input.images or [])
    keys = {img.media_reference.storage_key for img in images if img.media_reference}
    if not keys:
        raise RuntimeError("Expected an S3 reference for the workflow image.")
    print("Stored image keys:", sorted(keys))
