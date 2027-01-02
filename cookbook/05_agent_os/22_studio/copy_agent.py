"""
Copy a code-defined Docs Agent
==============================

Copy Docs Agent to a private Studio draft, then save new instructions as
version 2. Reload both versions. This example uses a temporary database and
makes no model calls.

Run: .venv/bin/python cookbook/05_agent_os/22_studio/copy_agent.py
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.agent.agent import get_agent_by_id
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.registry import Registry
from agno.run import RunContext
from agno.tools.studio import StudioTools


def search_docs(query: str) -> str:
    """Look up a guide in the local documentation."""
    return (
        "See the Memory guide."
        if "memory" in query.lower()
        else "See the Sessions guide."
    )


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        db = SqliteDb(db_file=str(Path(folder) / "studio.db"))
        model = OpenAIResponses(id="gpt-5.6-luna")
        docs = Agent(
            id="docs-agent",
            name="Docs Agent",
            db=db,
            model=model,
            instructions="Look up the reader's question.",
            tools=[search_docs],
            add_history_to_context=True,
        )
        registry = Registry(
            agents=[docs], dbs=[db], models=[model], tools=[search_docs]
        )
        studio = StudioTools(db=db, registry=registry)
        owner = RunContext(user_id="editor", session_id="review", run_id="example")
        target = "docs-agent-studio"

        copy = json.loads(
            studio.copy_agent(
                "docs-agent", target, "Docs Agent Studio", _agno_run_context=owner
            )
        )
        assert copy["ok"], copy
        edit = json.loads(
            studio.edit_agent(
                target,
                instructions="Search using both the reader's question and the previous topic.",
                expected_version=1,
                _agno_run_context=owner,
            )
        )
        assert edit["ok"], edit

        for version in (1, 2):
            draft = get_agent_by_id(
                db,
                target,
                version=version,
                published_only=False,
                strict=True,
                registry=registry,
            )
            assert draft is not None
            print(f"{target} v{version} (draft) — {draft.instructions}")

        assert db.get_current_config(target) is None
        print(f"Original — {docs.instructions}")
