"""Choose which workshop details an attendee or organizer can look up."""

from agno.agent import Agent
from agno.run import RunContext


def workshop_time() -> str:
    """Look up the public workshop schedule."""
    return "The workshop starts at 10 am on Friday."


def room_setup() -> str:
    """Look up the organizer's setup notes."""
    return "Arrange six tables with four chairs each."


def tools_for_user(run_context: RunContext):
    """Use a role supplied by the application to select the tools."""
    role = (run_context.session_state or {}).get("role", "attendee")
    tools = [workshop_time]
    if role == "organizer":
        tools.append(room_setup)
    print(role, [tool.__name__ for tool in tools])
    return tools


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=tools_for_user,
    instructions="""\
Use the available tools to look up workshop details.
Say which details you cannot check.
""",
)

if __name__ == "__main__":
    question = "When does the workshop start and how should we arrange the room?"
    agent.print_response(
        question,
        user_id="alex",
        session_state={"role": "attendee"},
        stream=True,
    )
    agent.print_response(
        question,
        user_id="sam",
        session_state={"role": "organizer"},
        stream=True,
    )
