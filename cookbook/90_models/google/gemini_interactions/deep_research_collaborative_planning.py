"""Refine a Deep Research plan and choose whether to execute it."""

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
            collaborative_planning=True,
            agent_poll_interval=5.0,
        )
        # Agno reads the previous interaction ID from this session on each follow-up.
        agent = Agent(
            model=model,
            db=db,
            session_id="tpu-plan",
            add_history_to_context=True,
        )
        for question in (
            "Propose a research plan for Google TPUs.",
            "Focus more on the differences between Google TPUs and competitor "
            "hardware, and less on the history.",
        ):
            reply = agent.run(question)
            reply.raise_for_status()
            print(reply.content)

        if input("Run the revised plan? [y/N] ").strip().lower() == "y":
            # This model belongs to this session alone. Do not change a shared model.
            model.collaborative_planning = False
            report = agent.run("I approve this plan. Please execute it.")
            report.raise_for_status()
            print(report.content)
