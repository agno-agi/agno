"""Print the AgentOS span trees for one synchronous run and one asynchronous run."""

import asyncio
from contextlib import closing
from tempfile import TemporaryDirectory
from typing import Optional

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os.routers.traces.schemas import TraceDetail, TraceNode
from agno.tracing import setup_tracing


def print_tree(nodes: list[TraceNode], depth: int = 0) -> None:
    for node in nodes:
        print(
            f"{'  ' * depth}{node.name} [{node.type}] {node.status} ({node.duration})"
        )
        print_tree(node.spans or [], depth + 1)


def show_run(db: SqliteDb, run_id: Optional[str]) -> None:
    if not run_id:
        raise RuntimeError("The agent returned no run ID.")
    trace = db.get_trace(run_id=run_id)
    if not trace:
        raise RuntimeError(
            f"No trace for run {run_id}. Check the tracing dependencies."
        )
    spans = db.get_spans(trace_id=trace.trace_id)
    detail = TraceDetail.from_trace_and_spans(trace, spans)
    print("Run", run_id)
    print_tree(detail.tree)


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/traces.db")) as db,
    ):
        setup_tracing(db=db)
        agent = Agent(
            id="trace-readback-agent",
            model="openai:gpt-6.1-terra",
            instructions="Answer in one short sentence.",
        )
        first = agent.run("What does a trace tell me?")
        first.raise_for_status()
        show_run(db, first.run_id)

        second = asyncio.run(agent.arun("What does a span measure?"))
        second.raise_for_status()
        show_run(db, second.run_id)
