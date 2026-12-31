"""Discover the A2A echo workflow and retrieve a task by its ID."""

import asyncio
from os import getenv


async def main() -> None:
    key = getenv("OS_SECURITY_KEY")
    if not key:
        raise SystemExit("Set OS_SECURITY_KEY to the same value as the server.")
    headers = {"Authorization": f"Bearer {key}"}
    from agno.client.a2a import A2AClient

    client = A2AClient("http://127.0.0.1:7777/a2a/workflows/reference-workflow")

    card = await client.aget_agent_card(headers=headers)
    if card is None:
        raise RuntimeError("The workflow did not return an Agent Card.")
    print("Connected to", card.name)

    task = await client.send_message("Ready for review", headers=headers)
    if not task.is_completed:
        raise RuntimeError(f"The workflow ended with status {task.status}.")
    print("Task", task.task_id, "in context", task.context_id)

    saved = await client.aget_task(task.task_id, headers=headers)
    if not saved.is_completed:
        raise RuntimeError(f"The saved task has status {saved.status}.")
    print("Saved reply", saved.content)


if __name__ == "__main__":
    asyncio.run(main())
