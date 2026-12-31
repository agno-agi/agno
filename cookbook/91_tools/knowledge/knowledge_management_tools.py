"""Load a sample policy and let an operator inspect the catalog without changing it."""

import asyncio
import json
from contextlib import closing
from os import getenv

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.knowledge.knowledge import Knowledge
from agno.tools.knowledge import KnowledgeManagementTools

if __name__ == "__main__":
    if not getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY for embeddings and the operator.")

    from agno.vectordb.qdrant import Qdrant

    with closing(Qdrant(collection="handbook", location=":memory:")) as vectors:
        knowledge = Knowledge(
            name="Handbook", content_db=InMemoryDb(), vector_db=vectors
        )
        knowledge.insert(
            name="Returns",
            text_content="Unopened items may be returned within 30 days.",
        )
        if not vectors.get_count():
            raise RuntimeError("Could not index the sample policy.")

        operator = Agent(
            model="openai:gpt-6.1-terra",
            tools=[
                KnowledgeManagementTools(
                    knowledge=knowledge,
                    include_tools=["list_content"],
                    ingest_url=False,
                    ingest_text=False,
                    remove_content=False,
                    add_instructions=False,
                )
            ],
            tool_call_limit=1,
            instructions="""\
List the catalog once without a host filter. Report each document's name and status.
Use the catalog metadata only. Do not guess what a document says.
""",
        )
        result = asyncio.run(operator.arun("What has been loaded into the handbook?"))
        result.raise_for_status()
        if not result.tools:
            raise RuntimeError("The operator skipped the catalog.")
        for call in result.tools:
            if (
                call.tool_call_error
                or not call.result
                or not json.loads(call.result).get("other")
            ):
                raise RuntimeError("Could not list the sample document.")
        print(result.content)
