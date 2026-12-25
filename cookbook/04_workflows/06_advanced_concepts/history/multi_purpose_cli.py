"""Choose a two-step workflow and ask follow-ups in the same CLI session."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.workflow import Step, Workflow

topics = {
    "support": "Help a customer troubleshoot a fictional app without requesting private information.",
    "workshop": "Prepare a hands-on workshop for beginners.",
    "tutor": "Help a student practice Python.",
}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("topic", choices=topics)
    topic = parser.parse_args().topic
    planner = Agent(
        model="openai:gpt-6.1-terra",
        instructions=f"""\
{topics[topic]}
Use earlier requests to interpret follow-ups.
Suggest one concrete next step.
""",
    )
    coach = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Turn the plan into a short task and a check for success.
Avoid repeating tasks from earlier replies.
""",
    )
    workflow = Workflow(
        name=topic,
        db=InMemoryDb(),
        add_workflow_history_to_steps=True,
        num_history_runs=3,
        steps=[Step(name="Plan", agent=planner), Step(name="Practice", agent=coach)],
    )
    print("Ask a question, then try 'What should I do next?' Type exit to finish.")
    workflow.cli_app(session_id=topic, user="Question", emoji="", stream=True)
