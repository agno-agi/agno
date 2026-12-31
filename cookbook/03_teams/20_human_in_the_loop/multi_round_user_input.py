"""Resume a team twice to collect a diner’s name and preferences."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.team import Team
from agno.tools import tool


@tool(requires_user_input=True, user_input_fields=["name"])
def collect_name(name: str) -> str:
    """Ask for the diner's first name."""
    return f"The diner's name is {name}."


@tool(requires_user_input=True, user_input_fields=["cuisine", "budget"])
def collect_preferences(cuisine: str, budget: str) -> str:
    """Ask about the preferred cuisine and budget."""
    return f"The diner prefers {cuisine} food and has a budget of {budget}."


def main(folder: str) -> None:
    db = SqliteDb(db_file=str(Path(folder) / "dinner.db"))
    survey = Agent(
        name="Dining Assistant",
        model="openai:gpt-6.1-terra",
        tools=[collect_name, collect_preferences],
        instructions="""\
First call collect_name and wait for the result.
Then call collect_preferences for the cuisine and budget.
Use both answers to suggest one dinner idea. Address the diner by name.
""",
        db=db,
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[survey],
        instructions="Delegate dinner planning to the Dining Assistant.",
        db=db,
    )
    result = team.run("What should I have for dinner tonight?")
    for _ in range(2):
        if not result.is_paused:
            break
        for requirement in result.active_requirements:
            if not requirement.needs_user_input or not requirement.user_input_schema:
                raise RuntimeError("Expected a request for user input.")
            print(f"{requirement.member_agent_name} needs input.")
            answers = {}
            for field in requirement.user_input_schema:
                value = input(f"{field.name}: ").strip()
                if not value:
                    raise SystemExit("Stopped without submitting an empty answer.")
                answers[field.name] = value
            requirement.provide_user_input(answers)

        result = team.continue_run(result)

    result.raise_for_status()
    for member in result.member_responses:
        member.raise_for_status()
    print(result.content)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        main(folder)
