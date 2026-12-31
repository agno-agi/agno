"""Compare two session deletions using a new S3 prefix reserved for this run."""

from argparse import ArgumentParser
from os import environ
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.media import Image
from agno.media.storage import S3MediaStorage


def stored_keys(client, bucket: str, prefix: str) -> list[str]:
    listing = client.list_objects_v2(Bucket=bucket, Prefix=prefix)
    return [item["Key"] for item in listing.get("Contents", [])]


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--delete-example",
        action="store_true",
        help="Create two sample sessions, delete both and sweep the second image.",
    )
    args = parser.parse_args()
    if not args.delete_example:
        parser.error(
            "Use --delete-example with a disposable bucket. One image will remain."
        )

    import boto3

    bucket = environ["MEDIA_S3_BUCKET"]
    region = environ.get("AWS_REGION")
    prefix = f"cookbook/delete-demo/{uuid4().hex}/"
    client = boto3.client("s3", region_name=region)
    storage = S3MediaStorage(bucket=bucket, region=region, prefix=prefix)
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(model="openai:gpt-6.1-terra", db=db, media_storage=storage)

    sample = (
        Path(__file__).resolve().parents[2] / "04_workflows/assets/step_io_flow.png"
    )
    image_path = Path(environ.get("MEDIA_IMAGE_PATH", sample))

    print("Example prefix:", prefix)
    keep = uuid4().hex
    sweep = uuid4().hex
    for session_id in [keep, sweep]:
        response = agent.run(
            "Describe the diagram in a sentence.",
            session_id=session_id,
            images=[
                Image(
                    content=image_path.read_bytes(), mime_type="image/png", format="png"
                )
            ],
        )
        response.raise_for_status()

    before = stored_keys(client, bucket, prefix)
    if len(before) != 2:
        raise RuntimeError("Expected two offloaded images. Check this example prefix.")
    print("Before deleting sessions:", len(before))
    agent.delete_session(session_id=keep)
    retained = stored_keys(client, bucket, prefix)
    print("After default deletion:", len(retained))
    if set(retained) != set(before):
        raise RuntimeError("Expected both images to remain after default deletion.")
    agent.delete_session(session_id=sweep, delete_media=True)
    remaining = stored_keys(client, bucket, prefix)
    print("Remaining keys:", remaining)
    if len(remaining) != 1:
        raise RuntimeError(
            "Object cleanup is best effort. Inspect this example prefix."
        )
