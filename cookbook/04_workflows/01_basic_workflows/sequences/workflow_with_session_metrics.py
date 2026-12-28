"""Measure a workflow that delegates a review to a team before an agent writes."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.team import Team
from agno.workflow import HumanReview, OnError, Step, Workflow

if __name__ == "__main__":
    reviewer = Agent(
        name="Reviewer",
        id="reviewer",
        model="openai:gpt-6.1-terra",
        role="Identify the feature a customer would notice.",
    )
    team = Team(
        name="Review desk",
        model="openai:gpt-6.1-terra",
        members=[reviewer],
        instructions="Ask Reviewer to identify a user-facing change. Return the finding.",
    )
    writer = Agent(
        name="Editor",
        model="openai:gpt-6.1-terra",
        instructions="Turn the finding into a one-line release note.",
    )
    workflow = Workflow(
        name="Release notes",
        db=InMemoryDb(),
        steps=[
            Step(
                name="Review",
                team=team,
                max_retries=0,
                human_review=HumanReview(on_error=OnError.fail),
            ),
            Step(name="Write", agent=writer, max_retries=0),
        ],
    )
    result = workflow.run(
        "Add PDF export. Rename two internal tests.", session_id="release"
    )
    result.raise_for_status()
    print(result.content)
    if result.metrics:
        print("Workflow seconds:", result.metrics.duration)
        for name, step in result.metrics.steps.items():
            print(name, step.executor_type, step.executor_name)
            if step.metrics:
                print("Step tokens:", step.metrics.total_tokens)
                print("Step seconds:", step.metrics.duration)
    session = workflow.get_session_metrics(session_id="release")
    if session:
        print("Session tokens from step metrics:", session.total_tokens)
        print("Check member runs separately for delegated work.")
