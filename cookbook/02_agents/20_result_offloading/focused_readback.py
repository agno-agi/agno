"""Read a short passage from a long, single-line search result without a model."""

import asyncio
import json
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.offload import ResultStore


async def read_excerpt(store: ResultStore, result_id: str) -> None:
    """Use the async search and read methods for the same passage."""
    matches = await store.asearch(result_id, "learning")
    match = matches[-1]
    page = await store.aread(
        result_id,
        start_line=match.line_number,
        start_char=match.char_offset,
        max_chars=80,
    )
    print("Async excerpt:", page.text)


if __name__ == "__main__":
    payload = json.dumps(
        {
            "results": [
                {"content": "learning: introduction. " + "background " * 2000},
                {"content": "learning: AGENTIC mode saves details through tools."},
            ]
        }
    )
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/results.db")) as db,
    ):
        store = ResultStore(db=db)
        ref = store.offload(
            session_id="focused-readback",
            run_id="example",
            tool_call_id="docs",
            tool_name="search_docs",
            tool_args={"query": "learning"},
            output=payload,
        )
        matches = store.search(ref.result_id, "learning")
        print("Original characters:", len(payload))
        print("Match offsets:", [match.char_offset for match in matches])

        # Both hits are on line one. Jump directly to the last match.
        match = matches[-1]
        page = store.read(
            ref.result_id,
            start_line=match.line_number,
            start_char=match.char_offset,
            max_chars=80,
        )
        print("Sync excerpt:", page.text)
        asyncio.run(read_excerpt(store, ref.result_id))
