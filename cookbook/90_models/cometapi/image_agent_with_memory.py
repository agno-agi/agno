"""Ask CometAPI about a receipt, then follow up using chat history.

Install sqlalchemy. This sends the sample receipt to the model and keeps
the conversation in a temporary SQLite database.
"""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.media import Image
from agno.models.cometapi import CometAPI

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/chat.db")) as db,
    ):
        cookbook = Path(__file__).resolve().parents[2]
        receipt = cookbook / "11_knowledge/testing_resources/restaurant_invoice.png"

        agent = Agent(
            model=CometAPI(id="gpt-5.6-luna"),
            db=db,
            session_id="receipt",
            add_history_to_context=True,
            num_history_runs=3,
        )

        agent.print_response(
            "List the items, prices and total on this receipt.",
            images=[Image(filepath=receipt)],
            stream=True,
        )
        agent.print_response("Which item was the most expensive?", stream=True)
