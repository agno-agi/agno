"""Generate a CSV and compare the returned bytes with its stored S3 copy."""

from os import environ
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.media.storage import S3MediaStorage
from agno.tools.file import FileGenerationTools

if __name__ == "__main__":
    session_id = uuid4().hex
    storage = S3MediaStorage(
        bucket=environ["MEDIA_S3_BUCKET"],
        region=environ.get("AWS_REGION"),
        prefix=f"cookbook/media/{session_id}/",
    )
    db = SqliteDb(db_file="tmp/storage/media.db")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        media_storage=storage,
        store_media=True,
        tool_call_limit=1,
        tools=[
            FileGenerationTools(
                include_tools=["generate_csv_file"],
                enable_pdf_generation=False,
                enable_docx_generation=False,
            )
        ],
        instructions="""\
Use the CSV generation tool to create the requested file.
Describe the columns and units in your reply.
""",
    )
    response = agent.run(
        "Create planets.csv listing the five largest planets and their diameters in km.",
        session_id=session_id,
    )
    response.raise_for_status()
    print(response.content)
    if not response.files or not response.files[0].content:
        raise RuntimeError("No CSV was returned. Check the tool call.")
    print("Returned bytes:", len(response.files[0].content))

    saved = db.get_session(session_id=session_id, session_type=SessionType.AGENT)
    if not saved or not saved.runs or not saved.runs[0].files:
        raise RuntimeError("No file found in the saved run.")
    stored = saved.runs[0].files[0]
    if not stored.media_reference or stored.content:
        raise RuntimeError("Expected an S3 reference in place of inline bytes.")
    print("Storage key:", stored.media_reference.storage_key)
    data = stored.get_content_bytes(storage=storage)
    if data != response.files[0].content:
        raise RuntimeError("S3 contents differ from the returned CSV.")
    print("Signed URL available:", bool(stored.get_url(storage=storage)))

    # Choose the destination locally instead of trusting a model-provided filename.
    output = Path("tmp/storage") / session_id / "planets.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(data)
    print("Verified CSV:", output)
