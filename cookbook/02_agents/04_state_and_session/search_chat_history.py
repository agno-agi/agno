"""Recover a database name from outside the last two turns."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses

agent = Agent(
    # Replay just the two recent turns from SQLite.
    model=OpenAIResponses(id="gpt-6.1-terra", store=False),
    db=SqliteDb(db_url="sqlite:///:memory:"),
    add_history_to_context=True,
    num_history_runs=2,
    search_chat_history=True,
    instructions="""\
Use search_chat_history to find details missing from the last two turns.
If a later turn corrects an earlier one, use the latest value.
""",
)

TURNS = [
    "Our staging database is called lumen-stage-7. Keep that in mind.",
    "Give me one tip for naming feature branches, in one sentence.",
    "Give me one tip for writing commit messages, in one sentence.",
    "Give me one tip for code review, in one sentence.",
    "What is our staging database called?",
]

if __name__ == "__main__":
    session_id = "project"
    for turn, message in enumerate(TURNS, start=1):
        response = agent.run(message, session_id=session_id)
        response.raise_for_status()
        print(f"--- turn {turn}: {message}")
        for tool in response.tools or []:
            print(f"tool: {tool.tool_name}({tool.tool_args})")
            if tool.tool_name == "search_chat_history":
                print(tool.result)
        print(response.content)
