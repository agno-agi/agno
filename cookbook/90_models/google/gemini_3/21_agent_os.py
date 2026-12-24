"""Serve the earlier agents, content team and research workflow together."""

from argparse import ArgumentParser
from pathlib import Path
from runpy import run_path

from agno.db.sqlite import SqliteDb
from agno.os import AgentOS


def lesson(filename: str, name: str):
    """Load a numbered lesson by path without running its main block."""
    return run_path(str(Path(__file__).with_name(filename)))[name]


def build_agent_os(
    db: SqliteDb, *, load_recipes: bool = False, trace: bool = False
) -> AgentOS:
    agents = [
        lesson("1_basic.py", "chat_agent"),
        lesson("2_tools.py", "finance_agent"),
        lesson("3_structured_output.py", "critic_agent"),
        lesson("4_search.py", "news_agent"),
        lesson("6_url_context.py", "url_agent"),
        lesson("8_image_input.py", "image_agent"),
        lesson("13_pdf_input.py", "doc_reader"),
        lesson("18_memory.py", "build_tutor")(db),
    ]
    # Indexing the two notes makes paid embedding requests at startup.
    if load_recipes:
        agents.append(lesson("17_knowledge.py", "build_recipe_agent")(db))

    return AgentOS(
        id="gemini-agent-os",
        agents=agents,
        teams=[lesson("19_team.py", "build_content_team")(db)],
        workflows=[lesson("20_workflow.py", "build_research_pipeline")(db)],
        db=db,
        tracing=trace,
    )


if __name__ == "__main__":
    from _db import lesson_db

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--load-recipes",
        action="store_true",
        help="Index two notes using Gemini embeddings",
    )
    parser.add_argument(
        "--trace", action="store_true", help="Trace requests in the temporary database"
    )
    args = parser.parse_args()
    with lesson_db() as db:
        server = build_agent_os(db, load_recipes=args.load_recipes, trace=args.trace)
        server.serve(app=server.get_app(), host="127.0.0.1")
