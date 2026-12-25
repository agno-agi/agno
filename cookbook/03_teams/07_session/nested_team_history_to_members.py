"""Give a nested research team access to its own earlier work."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run.team import TeamRunOutput
from agno.team import Team

if __name__ == "__main__":
    analyst = Agent(
        name="Analyst",
        model="openai:gpt-6.1-terra",
        role="Find one fact about the number provided.",
    )
    research = Team(
        name="Research",
        id="research_team",
        model="openai:gpt-6.1-terra",
        members=[analyst],
        instructions="""\
Ask Analyst for a new fact on the first request.
Use your own prior finding for follow-up questions.
""",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[research],
        db=InMemoryDb(),
        add_team_history_to_members=True,
        num_team_history_runs=5,
        store_member_responses=True,
        instructions="""\
Delegate each request to the whole Research team using member_id research_team.
Pass only the current question and report the finding.
""",
    )
    for question in (
        "Find one fact about the number 7.",
        "Which number did you study and what did you learn?",
    ):
        result = team.run(question, session_id="numbers")
        result.raise_for_status()
        print(result.content)
        for member in result.member_responses or []:
            member.raise_for_status()
            print(
                "Delegated to:",
                member.team_name
                if isinstance(member, TeamRunOutput)
                else member.agent_name,
            )
