"""Teach a support agent a reply pattern with two example conversations."""

from agno.agent import Agent
from agno.models.message import Message

agent = Agent(
    model="openai:gpt-6.1-terra",
    additional_input=[
        Message(role="user", content="I can't find yesterday's notes."),
        Message(
            role="assistant", content="Try the Recent tab. Do you see yesterday's date?"
        ),
        Message(role="user", content="I can't read the small text."),
        Message(
            role="assistant",
            content="Try increasing the zoom. Is the text clearer now?",
        ),
    ],
    instructions="Follow the style of the sample support replies.",
)

if __name__ == "__main__":
    agent.print_response("The page keeps showing an old version.", stream=True)
