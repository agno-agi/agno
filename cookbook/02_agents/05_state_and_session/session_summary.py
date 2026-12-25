"""Generate a summary and use it for the next turn in a study session."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses
from agno.session.summary import SessionSummaryManager

if __name__ == "__main__":
    tutor = Agent(
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        session_id="study-plan",
        enable_session_summaries=True,
        add_session_summary_to_context=True,
        session_summary_manager=SessionSummaryManager(
            model=OpenAIResponses(id="gpt-6.1-terra"),
            last_n_runs=3,
        ),
        instructions="Suggest one exercise that fits the student's available time.",
    )
    for question in (
        "I have 15 minutes each morning to practice Python.",
        "What could I do tomorrow?",
    ):
        response = tutor.run(question)
        response.raise_for_status()
        print(response.content)
        summary = tutor.get_session_summary()
        if not summary:
            raise RuntimeError("The tutor did not save a summary.")
        print("Study summary:", summary.summary)
