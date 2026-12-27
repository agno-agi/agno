"""Use a dedicated summary model to keep a sprint plan in context."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses
from agno.session import SessionSummaryManager
from agno.team import Team

if __name__ == "__main__":
    planner = Agent(
        name="Planner",
        model="openai:gpt-6.1-terra",
        role="Break a sprint plan into concrete steps.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[planner],
        db=InMemoryDb(),
        session_summary_manager=SessionSummaryManager(
            model=OpenAIResponses(id="gpt-5-mini")
        ),
        add_session_summary_to_context=True,
        instructions="""\
Ask Planner for milestones. Pass along any relevant details from the summary.
Describe the proposed plan without claiming work has been completed.
""",
    )
    session_id = "sprint"
    for message in (
        "Plan a two-week sprint for a documentation portal.",
        "Add testing and rollout milestones.",
        "What is the next action for this plan?",
    ):
        result = team.run(message, session_id=session_id)
        result.raise_for_status()
        print(result.content)
        summary = team.get_session_summary(session_id=session_id)
        if summary:
            print("Summary:", summary.summary)
            print("Topics:", ", ".join(summary.topics or []))
        else:
            print("No summary was saved.")
