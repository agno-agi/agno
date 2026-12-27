"""Choose a different tool for the same user when the session mode changes."""

from agno.agent import Agent


def get_greeting(name: str) -> str:
    """Welcome someone to the workshop."""
    return f"Welcome to the workshop, {name}!"


def get_farewell(name: str) -> str:
    """Thank someone for attending."""
    return f"Thanks for joining us, {name}!"


def get_tools(session_state: dict):
    """Choose a tool at the start of each run."""
    mode = session_state["mode"]
    print("Workshop mode:", mode)
    return [get_greeting] if mode == "arrival" else [get_farewell]


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=get_tools,
    cache_callables=False,
    instructions="""\
Call the available tool with the guest's name.
Return its message unchanged.
""",
)

if __name__ == "__main__":
    for mode in ("arrival", "departure"):
        agent.print_response(
            "Write a message for Alice.",
            session_id="workshop",
            user_id="host",
            session_state={"mode": mode},
            stream=True,
        )
