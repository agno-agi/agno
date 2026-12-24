"""Track shopping list changes across two requests in one team session."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.team import Team

shopper = Agent(
    name="Shopper",
    id="shopper",
    model="openai:gpt-6.1-terra",
    role="Use update_session_state to replace shopping_list with the remaining items.",
    add_session_state_to_context=True,
    enable_agentic_state=True,
)

team = Team(
    model="openai:gpt-6.1-terra",
    members=[shopper],
    db=InMemoryDb(),
    session_state={"shopping_list": []},
    add_session_state_to_context=True,
    enable_agentic_state=True,
    instructions="""\
Ask Shopper to update the list for each request.
Report only the items we still need.
""",
)

if __name__ == "__main__":
    team.print_response("Add milk, eggs and bread.", session_id="groceries")
    team.print_response("I picked up the eggs.", session_id="groceries")
    state = team.get_session_state(session_id="groceries")
    print("Still needed", state["shopping_list"])
