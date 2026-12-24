"""Let an agent maintain a shopping list using its built-in state tool."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        session_state={"shopping_list": []},
        enable_agentic_state=True,
        add_session_state_to_context=True,
        instructions="""Keep shopping_list up to date using update_session_state.
Save the complete list after each change. Remove items I have bought.""",
    )

    for message in ("Add milk, eggs and bread.", "I bought the eggs. What's left?"):
        response = agent.run(message, session_id="groceries")
        response.raise_for_status()
        print("Tools", [call.tool_name for call in response.tools or []])
        print(
            "Stored list",
            agent.get_session_state(session_id="groceries")["shopping_list"],
        )
