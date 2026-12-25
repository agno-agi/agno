"""Ask a follow-up question about a recipe file uploaded to Moonshot."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.media import File
from agno.models.moonshot import MoonShot

if __name__ == "__main__":
    recipes = File(
        filename="recipes.txt",
        mime_type="text/plain",
        content=(
            b"Lemon rice: simmer rice 15 minutes, then stir in lemon zest.\n"
            b"Mint peas: steam peas 4 minutes, then add fresh mint.\n"
        ),
    )
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/recipes.db")) as db,
    ):
        agent = Agent(
            model=MoonShot(id="kimi-k3", reasoning_effort="low"),
            db=db,
            session_id="recipes",
            add_history_to_context=True,
        )
        # Moonshot stores the upload independently of this temporary local session.
        first = agent.run(
            "Summarize the two recipes in the attached file.", files=[recipes]
        )
        first.raise_for_status()
        if not recipes.id or not recipes.id.startswith("ms://"):
            raise RuntimeError(
                "Moonshot did not return an upload ID. Check the file before retrying."
            )
        print("Moonshot file:", recipes.id)
        print(first.content)
        follow_up = agent.run(
            "Which of those recipes takes under five minutes? Include the steps."
        )
        follow_up.raise_for_status()
        print(follow_up.content)
