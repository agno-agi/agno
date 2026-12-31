"""Ask a writer, editor and fact checker to prepare a short article."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.google import Gemini
from agno.team import Team
from agno.tools.websearch import WebSearchTools


def build_content_team(db: SqliteDb) -> Team:
    writer = Agent(
        name="Writer",
        role="Search for primary sources and draft the article with links.",
        model=Gemini(id="gemini-3.7-flash"),
        tools=[WebSearchTools()],
        db=db,
    )
    editor = Agent(
        name="Editor",
        role="Check the draft for clarity and remove jargon.",
        model=Gemini(id="gemini-3.7-flash"),
        db=db,
    )
    checker = Agent(
        name="Fact Checker",
        role="Use Google Search to verify each claim and link to the evidence.",
        model=Gemini(id="gemini-3.7-flash", search=True),
        db=db,
    )
    return Team(
        name="Content Team",
        model=Gemini(id="gemini-3.1-pro-preview"),
        members=[writer, editor, checker],
        instructions="""\
Ask the writer for a draft. Send the draft to the editor and fact checker.
Publish the revised text in your answer with a short list of sources.
""",
        db=db,
        show_members_responses=True,
    )


if __name__ == "__main__":
    from _db import lesson_db

    with lesson_db() as db:
        team = build_content_team(db)
        team.print_response(
            "Write 150 words on how libraries digitize historic maps.", stream=True
        )
