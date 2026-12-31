"""Fill an instruction template with a name from session state."""

from agno.agent import Agent

agent = Agent(
    model="openai:gpt-6.1-terra",
    session_state={"user_name": "Maya"},
    instructions="""Address the user by name when you greet them.
Their name is {user_name}.""",
)

if __name__ == "__main__":
    agent.print_response("Welcome me to the workshop.", stream=True)
