"""Upload one workshop note, wait for indexing and search just that note.

Start _server.py with OPENAI_API_KEY for embeddings. A timeout leaves the
upload in place. Use its printed ID to check progress before removing it.
"""

import asyncio
from uuid import uuid4

from agno.client import AgentOSClient
from agno.os.routers.knowledge.schemas import ContentStatus

BASE_URL = "http://127.0.0.1:7778"


async def wait_until_processed(client: AgentOSClient, content_id: str) -> ContentStatus:
    """Poll an uploaded content item until processing reaches a terminal state."""
    for _ in range(60):
        status = await client.get_knowledge_content_status(content_id)
        print(f"Content status: {status.status.value}")
        if status.status is ContentStatus.COMPLETED:
            return status.status
        if status.status is ContentStatus.PARTIAL:
            print(f"Partial ingestion: {status.status_message}")
            return status.status
        if status.status is ContentStatus.FAILED:
            raise RuntimeError(status.status_message or "Knowledge processing failed")
        await asyncio.sleep(0.5)
    raise TimeoutError(f"Content {content_id} is still processing.")


async def manage_knowledge() -> None:
    client = AgentOSClient(base_url=BASE_URL)
    # Give each upload a distinct name and body, even on a shared demo server.
    workshop = uuid4().hex
    uploaded = await client.upload_knowledge_content(
        name=f"Workshop {workshop}",
        text_content=f"Workshop {workshop} meets in the Cedar Room at 10 am.",
        metadata={"workshop": workshop},
    )
    print("Upload accepted:", uploaded.id)
    await wait_until_processed(client, uploaded.id)

    try:
        content = await client.list_knowledge_content()
        print("Items on this page:", len(content.data))
        results = await client.search_knowledge(
            query="Where and when does the workshop meet?",
            filters={"workshop": workshop},
            limit=1,
        )
        if not results.data:
            print("No matching workshop note found.")
        for result in results.data:
            print(result.content)
    finally:
        deleted = await client.delete_knowledge_content(uploaded.id)
        print("Deleted content:", deleted.id)


if __name__ == "__main__":
    asyncio.run(manage_knowledge())
