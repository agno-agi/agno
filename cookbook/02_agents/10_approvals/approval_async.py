"""Review a Hacker News lookup before an async request."""

import asyncio
import time

import httpx
from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import AsyncSqliteDb
from agno.tools import tool


@approval(type="required")
@tool(requires_confirmation=True)
async def get_top_hackernews_stories(num_stories: int) -> str:
    """Read up to three current Hacker News headlines."""
    base = "https://hacker-news.firebaseio.com/v0"
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.get(f"{base}/topstories.json")
        response.raise_for_status()
        titles = []
        for story_id in response.json()[: max(0, min(num_stories, 3))]:
            story = await client.get(f"{base}/item/{story_id}.json")
            story.raise_for_status()
            if item := story.json():
                titles.append(item["title"])
    return "\n".join(titles) or "No stories available."


async def main() -> None:
    db = AsyncSqliteDb(db_url="sqlite+aiosqlite:///:memory:")
    try:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[get_top_hackernews_stories],
            db=db,
            instructions="""Use the get_top_hackernews_stories tool for the request.
Report its result or explain why it did not run.""",
        )

        run = await agent.arun("Fetch the top two stories on Hacker News.")
        if not run.is_paused:
            run.raise_for_status()
            raise RuntimeError("The model did not request the tool.")

        pending, count = await db.get_approvals(run_id=run.run_id, status="pending")
        if count != 1:
            raise RuntimeError("Expected one pending approval for this run.")
        record = pending[0]
        if len(record["requirements"]) != 1:
            raise RuntimeError("Expected exactly one tool call for this review.")
        request = record["requirements"][0]["tool_execution"]
        print(request["tool_name"], request["tool_args"])
        answer = await asyncio.to_thread(input, "Fetch the headlines? [y/N] ")
        allow = answer.strip().lower() == "y"
        decision = await db.update_approval(
            record["id"],
            expected_status="pending",
            status="approved" if allow else "rejected",
            resolved_by="sam@example.com",
            resolved_at=int(time.time()),
        )
        if decision is None:
            raise RuntimeError("Could not resolve the pending request.")
        print("Decision", decision["status"])

        result = await agent.acontinue_run(run_id=run.run_id, session_id=run.session_id)
        result.raise_for_status()
        print(result.content)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
