"""Keep the latest capital lookup in a session and clear it on a miss."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run import RunContext
from agno.tools import tool

CAPITALS = {"France": "Paris", "Germany": "Berlin", "Italy": "Rome"}


@tool(stop_after_tool_call=True)
def lookup_capital(country: str, run_context: RunContext) -> str:
    """Look up a country in a small local directory."""
    if run_context.session_state is None:
        run_context.session_state = {}
    name = country.strip().title()
    if name not in CAPITALS:
        run_context.session_state.pop("last_answer", None)
        return f"No entry for {name}."
    city = CAPITALS[name]
    run_context.session_state["last_answer"] = {"country": name, "city": city}
    return city


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        session_id="capitals",
        tools=[lookup_capital],
        tool_choice="required",
    )
    for country in ("France", "Germany", "Japan"):
        agent.print_response(f"Look up the capital of {country}.")
        print("Last answer:", agent.get_session_state().get("last_answer"))
