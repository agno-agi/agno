"""Follow the running summary of an API design discussion."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/01_3a_session_context_summary.db")
    user_id = "session@example.com"
    session_id = "api_design"
    learning = LearningMachine(session_context=True)
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
        add_history_to_context=True,
        instructions="""\
Keep answers brief. Explain one design choice at a time.
""",
    )

    for message in (
        "I'm designing a REST API for a todo app. PUT or PATCH for partial updates?",
        "Let's use PATCH. What should the URL look like?",
        "What did we decide about partial updates?",
    ):
        print(message)
        result = agent.run(message, user_id=user_id, session_id=session_id)
        result.raise_for_status()
        print(result.content)
        context = learning.recall(session_id=session_id).get("session_context")
        print(context.get_context_text() if context else "No session summary yet.")
