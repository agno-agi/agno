"""Follow a session and save a preference using the Python client.

Start _server.py with OPENAI_API_KEY. The client uses a new sample user
and removes only that user's tutorial session and memory when it exits.
"""

import asyncio
from contextlib import AsyncExitStack
from uuid import uuid4

from agno.client import AgentOSClient
from agno.db.base import SessionType

BASE_URL = "http://127.0.0.1:7778"
AGENT_ID = "assistant"


async def manage_session_and_memory() -> None:
    client = AgentOSClient(base_url=BASE_URL)
    user_id = f"python-client-{uuid4().hex}"

    # Clean up only this run's records, even if a later request fails.
    async with AsyncExitStack() as cleanup:
        session = await client.create_session(
            session_type=SessionType.AGENT,
            user_id=user_id,
            session_name="Workshop planning",
            agent_id=AGENT_ID,
        )
        session_id = session.session_id
        cleanup.push_async_callback(client.delete_session, session_id, user_id=user_id)
        print(f"Created session: {session_id}")

        run = await client.run_agent(
            agent_id=AGENT_ID,
            message="Give me a three-item checklist for hosting a workshop.",
            session_id=session_id,
            user_id=user_id,
        )
        run.raise_for_status()
        print(run.content)

        sessions = await client.get_sessions(
            session_type=SessionType.AGENT,
            component_id=AGENT_ID,
            user_id=user_id,
        )
        print(f"Sessions for user: {len(sessions.data)}")

        details = await client.get_session(
            session_id=session_id,
            session_type=SessionType.AGENT,
            user_id=user_id,
        )
        print(f"Session name: {details.session_name}")

        runs = await client.get_session_runs(
            session_id=session_id,
            session_type=SessionType.AGENT,
            user_id=user_id,
        )
        print(f"Runs in session: {len(runs)}")

        # Previews are a lightweight listing of every run, for navigating long sessions.
        previews = await client.aget_session_run_previews(
            session_id=session_id,
            session_type=SessionType.AGENT,
            user_id=user_id,
        )
        for preview in previews:
            print(f"Run {preview.run_index}: {preview.run_input}")

        # With limit, runs come back a page at a time, newest first; pass
        # before_run_index to load older ones.
        latest = await client.get_session_runs(
            session_id=session_id,
            session_type=SessionType.AGENT,
            user_id=user_id,
            limit=10,
        )
        print(
            f"Latest runs: {len(latest.data)} (older runs remaining: {latest.meta.has_more})"
        )

        renamed = await client.rename_session(
            session_id=session_id,
            session_name="Workshop checklist",
            session_type=SessionType.AGENT,
            user_id=user_id,
        )
        print(f"Renamed session: {renamed.session_name}")

        memory = await client.create_memory(
            memory="The user prefers concise workshop checklists.",
            user_id=user_id,
            topics=["preferences", "workshops"],
        )
        memory_id = memory.memory_id
        cleanup.push_async_callback(client.delete_memory, memory_id, user_id=user_id)
        print(f"Created memory: {memory_id}")

        memories = await client.list_memories(user_id=user_id)
        print(f"Memories for user: {len(memories.data)}")

        retrieved = await client.get_memory(memory_id, user_id=user_id)
        print(f"Retrieved memory: {retrieved.memory}")

        updated = await client.update_memory(
            memory_id=memory_id,
            memory="The user prefers concise, numbered workshop checklists.",
            user_id=user_id,
            topics=["preferences", "workshops", "numbered"],
        )
        print(f"Updated memory: {updated.memory}")

    print("Deleted the tutorial memory and session.")


if __name__ == "__main__":
    asyncio.run(manage_session_and_memory())
