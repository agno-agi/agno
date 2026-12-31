"""Use turn numbers to tell an old budget from a later correction."""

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

SETUP = [
    "I'm leading our billing migration to the new ledger service. The load-test budget is 4,200 dollars.",
    "Give me one tip for a rollback runbook, in one sentence.",
    "Correction: finance approved more, the load-test budget is now 6,000 dollars.",
    "Give me one tip for monitoring a cutover, in one sentence.",
    "Give me one tip for a customer maintenance notice, in one sentence.",
]

if __name__ == "__main__":
    session_id = "project"
    for message in SETUP:
        agent.run(message, session_id=session_id).raise_for_status()
    print(f"{len(SETUP)} turns stored, only the last 2 are in the history window.")

    response = agent.run("What's our load-test budget?", session_id=session_id)
    response.raise_for_status()
    for tool in response.tools or []:
        print(f"tool: {tool.tool_name}({tool.tool_args})")
        if tool.tool_name == "search_chat_history":
            print(tool.result)
    print(response.content)
