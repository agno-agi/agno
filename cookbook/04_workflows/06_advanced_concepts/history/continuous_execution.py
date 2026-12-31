"""Ask a tutor a follow-up question without repeating the lesson topic."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.workflow import Step, Workflow

if __name__ == "__main__":
    tutor = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Use the student's earlier questions to interpret follow-ups.
Explain one idea at a time and end with a short practice question.
""",
    )
    workflow = Workflow(
        name="Study session",
        db=InMemoryDb(),
        add_workflow_history_to_steps=True,
        num_history_runs=3,
        steps=[Step(name="Teach", agent=tutor)],
    )

    print("Try 'What is a Python list?' then 'How do I add an item?'")
    print("Type exit to end the lesson and clear the conversation.")
    workflow.cli_app(session_id="lesson", user="Student", emoji="", stream=True)
