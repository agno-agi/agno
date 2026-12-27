"""Replace the generated team prompt with a coaching brief."""

from agno.agent import Agent
from agno.team import Team

if __name__ == "__main__":
    coach = Agent(
        id="coach",
        name="Coach",
        model="openai:gpt-6.1-terra",
        role="Suggest a small change to a meeting routine.",
    )
    team = Team(
        name="Team Coach",
        model="openai:gpt-6.1-terra",
        members=[coach],
        system_message_role="system",
        system_message="""\
You are Team Coach. Help remote teams improve their meetings.
Use delegate_task_to_member with member_id coach for a practical suggestion.
End your answer with one concrete next action.
""",
    )
    result = team.run("Our standups often run late. What can we try this week?")
    result.raise_for_status()
    print(result.content)
