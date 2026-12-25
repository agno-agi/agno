"""Give the model a format to aim for when it writes a code review checklist."""

from agno.agent import Agent

agent = Agent(
    model="openai:gpt-6.1-terra",
    expected_output="A numbered list of five checks, each with a title and a one-sentence explanation.",
)

if __name__ == "__main__":
    agent.print_response(
        "What should I check when reviewing a Python function?", stream=True
    )
