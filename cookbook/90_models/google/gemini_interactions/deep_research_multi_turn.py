"""Follow up on a Deep Research report within one temporary SQLite session."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/research.db")) as db,
    ):
        model = GeminiInteractions(
            agent="deep-research-preview-04-2026",
            thinking_summaries="auto",
        )
        # Agno reads the previous interaction ID from this session on each follow-up.
        agent = Agent(
            model=model,
            db=db,
            session_id="batteries",
            add_history_to_context=True,
        )
        for question in (
            "Research solid-state battery commercialization and summarize the leading approaches.",
            "Which labs and companies lead on sulfide electrolytes? What milestones have they reported?",
            "Of the approaches we discussed, which has the clearest path to mass-market "
            "electric vehicles in the next five years?",
        ):
            reply = agent.run(question)
            reply.raise_for_status()
            print(reply.content)
