"""Choose a backup for the team leader based on the provider error."""

from agno.agent import Agent
from agno.models.fallback import FallbackConfig
from agno.team import Team

if __name__ == "__main__":
    researcher = Agent(
        name="Researcher",
        model="openai:gpt-6.1-terra",
        role="Extract the confirmed workshop details from the notes.",
    )
    writer = Agent(
        name="Writer",
        model="openai:gpt-6.1-terra",
        role="Turn the confirmed details into a short announcement.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        fallback_config=FallbackConfig(
            on_rate_limit=["openai:gpt-5.4-mini", "anthropic:claude-sonnet-4-6"],
            on_context_overflow=["anthropic:claude-sonnet-4-6"],
            on_error=["anthropic:claude-haiku-4-5"],
        ),
        members=[researcher, writer],
        instructions="""\
Ask Researcher to check the notes, then give Writer the confirmed details.
Return the announcement without any tentative arrangements.
""",
        store_member_responses=True,
    )

    result = team.run(
        "Announce the workshop change. The venue is now the library. "
        "The start time stays at 10 AM. Lunch is still under discussion."
    )
    result.raise_for_status()
    if result.metrics:
        for model in (result.metrics.details or {}).get("model", []):
            print("Leader model:", model.id)
    for member in result.member_responses or []:
        member.raise_for_status()
        print("Member model:", member.model)
    print(result.content)
