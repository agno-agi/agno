"""Route two research questions around a writing task in one team session."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.team import TeamRunOutput
from agno.team import Team, TeamMode

if __name__ == "__main__":
    from agno.models.openai import OpenAIResponses

    analyst = Agent(
        id="analyst",
        name="Data Analyst",
        model="openai:gpt-6.1-terra",
        role="Calculate changes in trial results.",
    )
    research = Team(
        id="research",
        name="Research Team",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[analyst],
        role="Analyze data from product trials.",
        add_history_to_context=True,
        instructions="""\
Ask the analyst to calculate the change on the first request.
For follow-ups, use the numbers in your own earlier task.
""",
    )
    writer = Agent(
        id="writer",
        name="Writer",
        model="openai:gpt-6.1-terra",
        role="Draft project announcements.",
    )
    team = Team(
        name="Project Team",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[research, writer],
        db=SqliteDb(db_file="tmp/nested_team_history.db"),
        add_history_to_context=True,
        mode=TeamMode.route,
        instructions="""\
Send each analysis request to the Research Team and announcements to the Writer.
Pass only the current request, with no details from previous turns.
""",
    )

    session_id = uuid4().hex
    for question in (
        "Analyze our coding assistant trial. Review time fell from 50 to 35 minutes.",
        "Write an announcement for Friday's product demo.",
        "Ask Research to repeat the original times and the percentage saved.",
    ):
        result = team.run(question, session_id=session_id)
        result.raise_for_status()
        if not result.member_responses:
            print("The leader answered directly.")
        for member in result.member_responses or []:
            member.raise_for_status()
            print(
                "Routed to:",
                member.team_name
                if isinstance(member, TeamRunOutput)
                else member.agent_name,
            )
        print(result.content)
