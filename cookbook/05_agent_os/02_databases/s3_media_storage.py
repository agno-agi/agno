"""Keep uploaded and generated files in a private S3 bucket."""

import os

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    bucket = os.getenv("AGNO_FILE_OUTPUT_S3_BUCKET", "").strip()
    if not bucket:
        raise ValueError(
            "AGNO_FILE_OUTPUT_S3_BUCKET must be set to the destination S3 bucket"
        )

    from agno.media.storage.s3 import AsyncS3MediaStorage
    from agno.tools.file import FileGenerationTools

    db = SqliteDb(db_file="tmp/agentos_media_storage.db")

    storage = AsyncS3MediaStorage(
        bucket=bucket,
        region=os.getenv("AWS_REGION"),
        prefix="agno/agentos/files/",
        presigned_url_expiry=3600,
    )

    file_agent = Agent(
        id="media-storage-agent",
        name="Media Storage Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        media_storage=storage,
        store_media=True,
        add_history_to_context=True,
        tools=[FileGenerationTools(all=True)],
        description="Analyze uploaded media and generate files stored in S3.",
        instructions="""\
Answer questions about attached files.
When the user requests an output file, use the matching generation tool.
Choose a descriptive filename with the correct extension.
Briefly explain what you read or generated.
""",
    )

    agent_os = AgentOS(
        id="agentos-media-storage",
        name="AgentOS Media Storage",
        agents=[file_agent],
        db=db,
        media_storage=storage,
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
