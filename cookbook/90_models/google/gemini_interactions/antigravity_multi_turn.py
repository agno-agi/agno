"""Continue a stored conversation and reuse its remote files across three turns."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/turns.db")) as db,
    ):
        model = GeminiInteractions(
            agent="antigravity-preview-09-2026",
            environment="remote",
        )
        agent = Agent(
            model=model,
            db=db,
            session_id="workshop",
            add_history_to_context=True,
        )
        first = agent.run(
            "Save the following workshop attendance figures to attendance.csv in the "
            "remote workspace. May had 12 attendees, June had 18, and July had 24."
        )
        first.raise_for_status()
        print(first.content)

        # Agno forwards the previous interaction ID. Reuse the remote files as well.
        interaction_id = (first.model_provider_data or {}).get("interaction_id")
        if not interaction_id:
            raise RuntimeError("No interaction ID was returned.")
        interaction = model.get_client().interactions.get(id=interaction_id)
        if not interaction.environment_id:
            raise RuntimeError("No remote environment ID was returned.")
        model.environment = interaction.environment_id

        for task in (
            "Read attendance.csv and save a three-slide HTML report as attendance.html.",
            "Review attendance.html and add the total attendance. Save a revised copy "
            "as final.html and include the total in your reply.",
        ):
            response = agent.run(task)
            response.raise_for_status()
            print(response.content)
