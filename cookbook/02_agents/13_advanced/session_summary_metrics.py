"""Compare reply and summary tokens across two turns in the same session."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses
from agno.session import SessionSummaryManager

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        session_summary_manager=SessionSummaryManager(
            model=OpenAIResponses(id="gpt-5.4-mini")
        ),
        add_session_summary_to_context=True,
    )
    session_id = "hiking"
    for message in (
        "Plan a short Saturday hike for three beginners.",
        "Adjust the plan for rain and tell me what to pack.",
    ):
        result = agent.run(message, session_id=session_id)
        result.raise_for_status()
        print(result.content)
        if result.metrics:
            print("Run tokens:", result.metrics.total_tokens)
            for role, models in (result.metrics.details or {}).items():
                for model in models:
                    print(role, model.id, model.total_tokens)
        session = agent.get_session_metrics(session_id=session_id)
        if session:
            print("Session tokens:", session.total_tokens)
        if not result.metrics or not (result.metrics.details or {}).get(
            "session_summary_model"
        ):
            print("No summary model usage was recorded for this turn.")
            continue
        summary = agent.get_session_summary(session_id=session_id)
        if summary:
            print("Stored summary:", summary.summary)
