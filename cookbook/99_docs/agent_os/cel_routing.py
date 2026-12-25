"""Route support tickets by their exact prefix with a Studio CEL condition."""

from agno.agent import Agent
from agno.workflow import Condition, Step, Workflow


def main() -> None:
    urgent = Agent(
        name="Urgent Handler",
        model="openai:gpt-6.1-terra",
        instructions="""\
Begin with "Urgent".
Give the first incident triage step and identify who to alert.
""",
    )
    normal = Agent(
        name="Normal Handler",
        model="openai:gpt-6.1-terra",
        instructions="""\
Begin with "Normal".
Suggest a routine support check and ask one clarifying question.
""",
    )
    workflow = Workflow(
        name="CEL Input Routing",
        steps=[
            Condition(
                name="Urgent Check",
                evaluator='input.startsWith("urgent:")',
                steps=[Step(name="Handle Urgent", agent=urgent)],
                else_steps=[Step(name="Handle Normal", agent=normal)],
            )
        ],
    )
    for message in (
        "urgent: our payment service is down",
        "How do I update an invoice?",
    ):
        answer = workflow.run(message)
        answer.raise_for_status()
        print(message)
        print(answer.content)


if __name__ == "__main__":
    main()
