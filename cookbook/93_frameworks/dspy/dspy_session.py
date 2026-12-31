"""Check which details a DSPy program recalls from a saved conversation."""

from uuid import uuid4

from agno.agents.dspy import DSPyAgent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    import dspy

    agent = DSPyAgent(
        name="Trip planner",
        program=dspy.ChainOfThought("question -> answer"),
        lm=dspy.LM("openai/gpt-6.1-terra"),
        db=SqliteDb(db_file="tmp/dspy_trips.db"),
    )

    session_id = str(uuid4())
    for question in [
        "We have three days in Kyoto. Suggest a morning walk.",
        "Which city are we visiting and how long will we stay?",
    ]:
        reply = agent.run(question, session_id=session_id)
        reply.raise_for_status()
        print(reply.content)

    session = agent.get_session(session_id=session_id)
    if session and session.runs:
        print("Saved runs:", len(session.runs))
