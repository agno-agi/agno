"""Use instructions to turn meeting notes into a list of action items."""

from agno.agent import Agent

agent = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Extract the action items from the meeting notes.
For each one, name the owner and the deadline. Write "unassigned" for missing owners.
If a deadline is missing, write "no deadline".
""",
)

if __name__ == "__main__":
    agent.print_response(
        "Maya will send the draft by Friday. Leo agreed to review it. "
        "We still need someone to book the room for Monday's workshop.",
        stream=True,
    )
