"""Summarize three release notes concurrently and print the results in input order."""

import asyncio

from agno.agent import Agent


async def main() -> None:
    editor = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""Write a one-line summary of the change for a customer.
Keep the version number and avoid technical jargon.""",
    )
    notes = {
        "Search": "1.4 reduces indexing time for large folders.",
        "Export": "2.3 adds CSV export for filtered results.",
        "Editor": "3.1 restores unsaved drafts after a restart.",
    }

    tasks = [editor.arun(note, session_id=feature) for feature, note in notes.items()]
    results = await asyncio.gather(*tasks)
    for feature, result in zip(notes, results):
        result.raise_for_status()
        print(feature, result.content)


if __name__ == "__main__":
    asyncio.run(main())
