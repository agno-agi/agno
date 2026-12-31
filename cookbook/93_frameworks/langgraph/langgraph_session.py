"""Recall the destination from a previous LangGraph turn stored in SQLite."""

from uuid import uuid4

from agno.agents.langgraph import LangGraphAgent
from agno.db.sqlite import SqliteDb
from langgraph_basic import build_graph

if __name__ == "__main__":
    agent = LangGraphAgent(
        name="Rail guide",
        graph=build_graph(),
        db=SqliteDb(db_file="tmp/rail_guide.db"),
    )

    session_id = str(uuid4())
    for question in [
        "We have one day in Kyoto. Suggest a walk near the station.",
        "Which city are we in and how much time do we have?",
    ]:
        reply = agent.run(question, session_id=session_id)
        reply.raise_for_status()
        print(reply.content)

    session = agent.get_session(session_id=session_id)
    if session and session.runs:
        print("Saved runs:", len(session.runs))
