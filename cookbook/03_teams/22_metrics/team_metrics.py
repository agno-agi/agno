"""Compare the leader, member and session metrics for one delegated task."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.team import Team

if __name__ == "__main__":
    analyst = Agent(
        name="Analyst",
        id="analyst",
        role="Calculate the percentage change and show the calculation.",
        model="openai:gpt-6.1-terra",
    )
    team = Team(
        name="Weekly sales",
        model="openai:gpt-6.1-terra",
        members=[analyst],
        instructions="Delegate the calculation to Analyst, then report the change in one sentence.",
        db=InMemoryDb(),
        store_member_responses=True,
    )
    result = team.run(
        "We sold 80 copies last week and 100 this week. What changed?",
        session_id="sales",
    )
    result.raise_for_status()
    print(result.content)
    for message in result.messages or []:
        if message.role == "assistant" and message.metrics:
            print("Leader message tokens:", message.metrics.total_tokens)
    if result.metrics:
        print("Leader run tokens:", result.metrics.total_tokens)
        for role, models in (result.metrics.details or {}).items():
            for model in models:
                print(role, model.id, model.total_tokens)

    if not result.member_responses:
        print("No member run recorded. The leader may have answered directly.")
    for member in result.member_responses or []:
        member.raise_for_status()
        if member.metrics:
            print("Member run tokens:", member.metrics.total_tokens)
    session = team.get_session_metrics(session_id="sales")
    if session:
        print("Session tokens:", session.total_tokens)
