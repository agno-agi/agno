"""Use a tool hook to save customer profiles for a later lookup."""

from typing import Any, Callable

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run import RunContext


def create_profile(customer_id: str, name: str) -> str:
    """Create a sample customer profile."""
    return f"Created profile {customer_id} for {name}."


def find_profile(run_context: RunContext, customer_id: str) -> str:
    """Look up a profile saved in this session."""
    profiles = (run_context.session_state or {}).get("profiles", {})
    return profiles.get(customer_id, "Profile not found.")


def remember_profile(
    run_context: RunContext,
    function_name: str,
    function_call: Callable,
    arguments: dict[str, Any],
) -> str:
    result = function_call(**arguments)
    if function_name == "create_profile":
        if run_context.session_state is None:
            run_context.session_state = {}
        profiles = run_context.session_state.setdefault("profiles", {})
        profiles[arguments["customer_id"]] = arguments["name"]
    return result


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        tools=[create_profile, find_profile],
        tool_hooks=[remember_profile],
        session_state={"profiles": {}},
        instructions="""Use create_profile for new customers and find_profile for lookups.
Report the result returned by the tool.""",
    )

    for message in ("Create customer 789 named Tom.", "Look up customer 789."):
        response = agent.run(message, session_id="customers")
        response.raise_for_status()
        print(response.content)
        print("Profiles", agent.get_session_state(session_id="customers")["profiles"])
