"""Pass a reader profile and a time budget to one agent run."""

from agno.agent import Agent


def reader_profile() -> str:
    return "A beginner learning Python who enjoys puzzles."


agent = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Use the reader profile to choose one exercise.
Give the reader a starting hint and an estimate within the time budget.
""",
)

if __name__ == "__main__":
    response = agent.run(
        "What should I practice next?",
        dependencies={"profile": reader_profile, "minutes": 15},
        add_dependencies_to_context=True,
    )
    response.raise_for_status()
    print(response.content)
