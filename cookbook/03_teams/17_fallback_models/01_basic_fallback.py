"""Give the team leader a backup model while members keep their own models."""

from agno.agent import Agent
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
        fallback_models=["anthropic:claude-sonnet-4-6"],
        members=[researcher, writer],
        instructions="""\
Ask Researcher to check the notes, then give Writer the confirmed details.
Return the announcement without any tentative arrangements.
""",
        store_member_responses=True,
    )

    result = team.run(
        "Announce the workshop change. The date moved to Friday. "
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
