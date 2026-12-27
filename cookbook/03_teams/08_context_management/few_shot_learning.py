"""Give a support team examples of when to troubleshoot and when to escalate."""

from agno.agent import Agent
from agno.models.message import Message
from agno.team import Team

helper = Agent(
    name="Helper",
    id="helper",
    model="openai:gpt-6.1-terra",
    role="Suggest a simple troubleshooting step.",
)
specialist = Agent(
    name="Specialist",
    id="specialist",
    model="openai:gpt-6.1-terra",
    role="Tell the customer what to include in a support request.",
)
team = Team(
    model="openai:gpt-6.1-terra",
    members=[helper, specialist],
    additional_input=[
        Message(role="user", content="My file is missing."),
        Message(
            role="assistant", content="Try opening Recent files. Is it listed there?"
        ),
        Message(role="user", content="I tried Recent and the file is still missing."),
        Message(
            role="assistant",
            content="Please ask support to check the backup. Include the file name.",
        ),
    ],
    instructions="""\
Ask Helper for a first step. If the customer already tried it, ask Specialist instead.
Use the short reply style in the examples.
""",
)

if __name__ == "__main__":
    team.print_response("My photos are missing.", stream=True)
    team.print_response(
        "I checked Recent and my photos are still missing.", stream=True
    )
