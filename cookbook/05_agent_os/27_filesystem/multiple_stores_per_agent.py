"""
AgentOS File System - Choose Tools Per Store
=================================================

One agent works with two namespaces: its own drafts, which it may change, and a
team handbook it can only read. This example uses ``tools`` to assign specific
operations to each store. For automatic tool names, use the filesystem list
in multiple_stores_agent.py.

Every FileSystemTools registers the same tool names, and an agent keeps the first
registration per name. ``include_tools`` splits the surface so the names do not
collide: the drafts toolkit contributes the write tools, the handbook toolkit
the read tools.

AgentOS discovers filesystems attached through ``tools`` as well as the setting.
The browser routes address a store by ``filesystem_id``.

Prerequisites: OPENAI_API_KEY is needed only for agent runs
Run: .venvs/demo/bin/python cookbook/05_agent_os/27_filesystem/multiple_stores_per_agent.py
Try: curl "http://localhost:7777/filesystem/entries?filesystem_id=analyst/drafts"
     curl "http://localhost:7777/filesystem/entries?filesystem_id=team/handbook"
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(
        id="filesystem-db",
        db_file="tmp/filesystem_multiple_stores.db",
    )

    drafts = FileSystem(db, namespace="analyst/drafts")
    handbook = FileSystem(db, namespace="team/handbook")

    analyst = Agent(
        id="analyst",
        name="Analyst",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[
            drafts.tools(
                name="drafts",
                include_tools=["write_file", "append_file", "replace_lines"],
            ),
            handbook.tools(name="handbook", read_only=True),
        ],
        instructions="""\
You write analysis drafts that follow the team handbook.
read_file, list_files and search_content read the team handbook. You cannot change it.
write_file, append_file and replace_lines write your own drafts.
""",
    )

    agent_os = AgentOS(
        id="filesystem-os",
        description="AgentOS with one agent holding a writable and a read-only filesystem.",
        db=db,
        agents=[analyst],
    )

    if handbook.read("style.md") is None:
        handbook.write(
            "style.md",
            "Lead with the conclusion. Cite every number.\n",
            overwrite=False,
        )
    if drafts.read("q3-review.md") is None:
        drafts.write(
            "q3-review.md", "# Q3 review\n\nDraft in progress.\n", overwrite=False
        )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
