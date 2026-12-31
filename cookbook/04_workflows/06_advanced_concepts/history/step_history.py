"""Compare a shared meal-planning history with history limited to a single step."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.workflow import Step, Workflow


def meal_planner() -> Workflow:
    cook = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Suggest a dinner that fits this request and earlier preferences.
List the main ingredients.
""",
    )
    chef = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Write a short recipe for the suggested dinner.
Respect any preferences mentioned in previous turns.
""",
    )
    return Workflow(
        name="Meal planner",
        db=InMemoryDb(),
        add_workflow_history_to_steps=True,
        steps=[Step(name="Suggest", agent=cook), Step(name="Recipe", agent=chef)],
    )


def newsletter() -> Workflow:
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Explain the current topic in two sentences.
Include an example.
""",
    )
    editor = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Turn the notes into a short newsletter.
Connect this topic to the previous issue if available.
""",
    )
    return Workflow(
        name="Newsletter",
        db=InMemoryDb(),
        steps=[
            Step(name="Research", agent=researcher),
            Step(name="Edit", agent=editor, add_workflow_history=True),
        ],
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--newsletter",
        action="store_true",
        help="Give only the editor access to history.",
    )
    if parser.parse_args().newsletter:
        workflow = newsletter()
        print(
            "Try 'Python lists' then 'Python tuples'. Only the editor sees the earlier issue."
        )
    else:
        workflow = meal_planner()
        print("Try 'I prefer vegetarian dinners' then 'What can I make with rice?'")
    print("Type exit to finish.")
    workflow.cli_app(session_id="planning", user="Request", emoji="", stream=True)
