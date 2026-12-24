"""Replace a saved list with a pickup time and inspect which keys remain."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        overwrite_db_session_state=True,
        add_session_state_to_context=True,
    )

    for state in ({"shopping_list": ["potatoes"]}, {"pickup_time": "16:30"}):
        response = agent.run(
            "Summarize the current order details.",
            session_id="order",
            session_state=state,
        )
        response.raise_for_status()
        print("Stored fields", agent.get_session_state(session_id="order"))
