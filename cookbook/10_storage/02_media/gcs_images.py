"""Inspect how GCSMediaStorage handles image bytes and optional URLs."""

from argparse import ArgumentParser
from os import environ
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.media import Image
from agno.media.storage import GCSMediaStorage

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url", help="A trusted public image URL to send instead of the sample PNG."
    )
    parser.add_argument(
        "--persist-url",
        action="store_true",
        help="Download and store a copy of the URL.",
    )
    args = parser.parse_args()
    if args.url and not args.url.startswith("https://"):
        parser.error("Use a trusted public HTTPS image URL.")
    if args.persist_url and not args.url:
        parser.error("--persist-url requires --url")

    session_id = uuid4().hex
    storage = GCSMediaStorage(
        bucket=environ["MEDIA_GCS_BUCKET"],
        project=environ.get("GCP_PROJECT"),
        prefix=f"cookbook/media/{session_id}/",
        persist_remote_urls=args.persist_url,
    )

    sample = (
        Path(__file__).resolve().parents[2] / "04_workflows/assets/step_io_flow.png"
    )
    image_path = Path(environ.get("MEDIA_IMAGE_PATH", sample))

    image = (
        Image(url=args.url)
        if args.url
        else Image(content=image_path.read_bytes(), mime_type="image/png", format="png")
    )

    db = SqliteDb(db_file="tmp/storage/media.db")
    agent = Agent(model="openai:gpt-6.1-terra", db=db, media_storage=storage)
    result = agent.run(
        "Describe this image in one sentence.", images=[image], session_id=session_id
    )
    result.raise_for_status()
    print(result.content)

    saved = db.get_session(session_id=session_id, session_type=SessionType.AGENT)
    if (
        not saved
        or not saved.runs
        or not saved.runs[0].input
        or not saved.runs[0].input.images
    ):
        raise RuntimeError("The image was not saved.")
    stored = saved.runs[0].input.images[0]
    if args.url and not args.persist_url:
        if stored.url != args.url or stored.media_reference:
            raise RuntimeError("Expected the original URL without a storage key.")
        print("Kept the original URL without uploading.")
    elif stored.media_reference and not stored.content:
        print("Storage key:", stored.media_reference.storage_key)
        print("Bytes stored:", stored.media_reference.size)
    else:
        raise RuntimeError("No storage reference found. The image may still be inline.")
