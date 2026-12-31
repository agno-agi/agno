"""Refresh the same pages and skip embeddings for unchanged content."""

import asyncio

from knowledge import build_knowledge


async def main():
    knowledge = build_knowledge()
    url = "https://docs.agno.com"
    await knowledge.aingest(url=url, max_pages=3)
    report = await knowledge.aingest(url=url, max_pages=3, on_progress=print)
    print(report.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(main())
