"""Fetch a session file and choose whether to delete its bytes with the session."""

import os
from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.media.storage.base import AsyncMediaStorage
from agno.media.storage.local import AsyncLocalMediaStorage
from agno.os import AgentOS
from fastapi import FastAPI


def app(*, use_s3: bool = False) -> FastAPI:
    storage: AsyncMediaStorage
    if use_s3:
        bucket = os.getenv("AGNO_FILE_OUTPUT_S3_BUCKET", "").strip()
        if not bucket:
            raise ValueError(
                "Set AGNO_FILE_OUTPUT_S3_BUCKET to a disposable S3 bucket."
            )
        from agno.media.storage.s3 import AsyncS3MediaStorage

        storage = AsyncS3MediaStorage(
            bucket=bucket,
            region=os.getenv("AWS_REGION"),
            prefix="agno/agentos/files/",
            presigned_url_expiry=3600,
        )
        db = SqliteDb(db_file="tmp/agentos_media_delete.db")
    else:
        storage = AsyncLocalMediaStorage(base_path="tmp/session_media")
        db = SqliteDb(db_file="tmp/local_media_delete.db")

    file_agent = Agent(
        id="media-delete-agent",
        name="Media Delete Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        media_storage=storage,
        store_media=True,
        description="Answer questions about attached files.",
    )

    agent_os = AgentOS(
        id="agentos-media-delete",
        name="AgentOS Media Delete",
        agents=[file_agent],
        db=db,
        media_storage=storage,  # the read and delete routes resolve keys through this
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--s3", action="store_true", help="Store files in a disposable S3 bucket."
    )
    args = parser.parse_args()
    uvicorn.run(app(use_s3=args.s3), host="127.0.0.1", port=7777)
