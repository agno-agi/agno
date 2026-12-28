"""Keep uploaded and generated files in a private Google Cloud Storage bucket."""

import os

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    bucket = os.getenv("AGNO_FILE_OUTPUT_GCS_BUCKET", "").strip()
    if not bucket:
        raise ValueError(
            "AGNO_FILE_OUTPUT_GCS_BUCKET must be set to the destination GCS bucket"
        )

    from agno.media.storage.gcs import AsyncGCSMediaStorage
    from agno.tools.file import FileGenerationTools

    db = SqliteDb(db_file="tmp/agentos_gcs_media_storage.db")

    storage = AsyncGCSMediaStorage(
        bucket=bucket,
        project=os.getenv("GCP_PROJECT"),
        credentials_path=os.getenv("GOOGLE_APPLICATION_CREDENTIALS"),
        prefix="agno/agentos/files/",
        presigned_url_expiry=3600,
    )

    file_agent = Agent(
        id="gcs-media-storage-agent",
        name="GCS Media Storage Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        media_storage=storage,
        store_media=True,
        add_history_to_context=True,
        tools=[FileGenerationTools(all=True)],
        description="Analyze uploaded media and generate files stored in GCS.",
        instructions="""\
Answer questions about attached files.
When the user requests an output file, use the matching generation tool.
Choose a descriptive filename with the correct extension.
Briefly explain what you read or generated.
""",
    )

    agent_os = AgentOS(
        id="agentos-gcs-media-storage",
        name="AgentOS GCS Media Storage",
        agents=[file_agent],
        db=db,
        media_storage=storage,
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
