"""Serve the earlier agents, content team and research workflow together."""

from argparse import ArgumentParser

from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from annual_reports import finance_agent
from city_itinerary import chat_agent
from content_team import build_content_team
from google_search import news_agent
from image_input import image_agent
from movie_review import critic_agent
from pdf_input import doc_reader
from research_workflow import build_research_pipeline
from tutor_memory import build_tutor
from url_context import url_agent


def build_agent_os(
    db: SqliteDb, *, load_recipes: bool = False, trace: bool = False
) -> AgentOS:
    agents = [
        chat_agent,
        finance_agent,
        critic_agent,
        news_agent,
        url_agent,
        image_agent,
        doc_reader,
        build_tutor(db),
    ]
    # Indexing the two notes makes paid embedding requests at startup.
    if load_recipes:
        from recipe_knowledge import build_recipe_agent

        agents.append(build_recipe_agent(db))

    return AgentOS(
        id="gemini-agent-os",
        agents=agents,
        teams=[build_content_team(db)],
        workflows=[build_research_pipeline(db)],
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
