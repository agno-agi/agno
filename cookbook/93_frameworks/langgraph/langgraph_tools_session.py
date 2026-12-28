"""Use a destination from one turn to call a different tool on the next."""

from uuid import uuid4

from agno.agents.langgraph import LangGraphAgent
from agno.db.sqlite import SqliteDb
from langgraph_tools import build_graph

if __name__ == "__main__":
    agent = LangGraphAgent(
        name="Ticket desk",
        graph=build_graph(),
        db=SqliteDb(db_file="tmp/ticket_desk.db"),
    )

    session_id = str(uuid4())
    for question in [
        "Use the departure tool to look up the train to Osaka.",
        "Use the fare tool for that same destination.",
        "Summarize the time and price using our conversation.",
    ]:
        agent.print_response(question, session_id=session_id, stream=True)

    session = agent.get_session(session_id=session_id)
    if session and session.runs:
        print("\nTools by turn")
        for run in session.runs:
            print("Saved tools:", [tool.tool_name for tool in run.tools or []])
