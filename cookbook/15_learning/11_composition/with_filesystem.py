"""Combine learning tools and database-backed files with custom instructions."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.learn import LearningMachine, LearningMode, UserMemoryConfig
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/11_with_filesystem.db")

    learning = LearningMachine(
        db=db,
        model=OpenAIResponses(id="gpt-6.1-terra"),
        user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
    )
    fs = FileSystem(db, namespace="composition-notes")

    USER_ID = "composer@example.com"

    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[*learning.get_tools(user_id=USER_ID), fs.tools()],
        instructions=f"""\
You are a research assistant. Keep running notes on topics you research.
{learning.instructions()}
{fs.instructions()}
""",
        user_id=USER_ID,
    )

    agent.print_response(
        "Note down: the vector-db comparison is due Friday. And remember that "
        "I want conclusions first in every summary.",
        stream=True,
    )
    print("Preferences and files")
    print(learning.build_context(user_id=USER_ID))
    for f in fs.list():
        print(f.path)
