"""Moderate two posts, reject a blank post and inspect the saved session."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.exceptions import CheckTrigger, InputCheckError
from agno.models.typesafe import Jev
from agno.run.agent import RunInput
from pydantic import BaseModel, Field


class Moderation(BaseModel):
    """Moderate a community forum post."""

    spam: bool = Field(description="The post is unsolicited advertising")
    abusive: bool = Field(description="The post insults or threatens someone")


def reject_empty_posts(run_input: RunInput) -> None:
    if not run_input.input_content_string().strip():
        raise InputCheckError(
            "Empty post", check_trigger=CheckTrigger.INPUT_NOT_ALLOWED
        )


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/moderation.db")) as db,
    ):
        agent = Agent(
            model=Jev(),
            output_schema=Moderation,
            pre_hooks=[reject_empty_posts],
            db=db,
        )
        session_id = "forum-moderation"
        for post in [
            "Buy cheap watches at example.shop!!!",
            "Has anyone tried the new release?",
            "   ",
        ]:
            run = agent.run(post, session_id=session_id)
            print(f"{post!r}: status={run.status.value} content={run.content}")

        session = agent.get_session(session_id=session_id)
        print(f"Runs stored in session: {len(session.runs or []) if session else 0}")
