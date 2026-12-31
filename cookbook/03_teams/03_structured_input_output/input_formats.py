"""Send a question to a team as a message, a list of strings or a conversation."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.team import Team

tutor = Agent(
    name="Tutor",
    model="openai:gpt-6.1-terra",
    role="Explain programming concepts to beginners using short examples.",
)
team = Team(model="openai:gpt-6.1-terra", members=[tutor])

if __name__ == "__main__":
    inputs: dict[str, dict | list] = {
        "message": {
            "role": "user",
            "content": "Explain a Python list in one sentence.",
        },
        "strings": ["What is a Python list?", "Give one short example."],
        "conversation": [
            {"role": "user", "content": "What is a Python list?"},
            {"role": "assistant", "content": "A list keeps items in order."},
            {"role": "user", "content": "How can I add an item to it?"},
        ],
    }
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=inputs, nargs="?", default="message")
    args = parser.parse_args()
    team.print_response(inputs[args.format], stream=True)
