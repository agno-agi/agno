"""Check off deployment steps and inspect how the saved plan changes."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, SessionContextConfig

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/01_3b_session_context_planning.db")
    user_id = "planner@example.com"
    session_id = "deploy_app"
    learning = LearningMachine(
        session_context=SessionContextConfig(enable_planning=True)
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
        add_history_to_context=True,
        instructions="""\
Suggest one next step. Never claim that you performed a release.
""",
    )

    for message in (
        "Let's plan a release in three steps. Build a package, test it, then deploy.",
        "The package is built. What should I test next?",
        "The tests passed. What's left?",
    ):
        print(message)
        result = agent.run(message, user_id=user_id, session_id=session_id)
        result.raise_for_status()
        print(result.content)
        context = learning.recall(session_id=session_id).get("session_context")
        print(context.get_context_text() if context else "No session summary yet.")
