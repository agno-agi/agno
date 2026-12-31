"""Record two architecture decisions and compare the alternatives across sessions."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import DecisionLogConfig, LearningMachine, LearningMode
from agno.team import Team

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/learning.db")) as db,
    ):
        solutions_architect = Agent(
            name="Solutions Architect",
            model="openai:gpt-6.1-terra",
            role="Compare the proposed system designs.",
        )
        cost_analyst = Agent(
            name="Cost Analyst",
            model="openai:gpt-6.1-terra",
            role="Explain cost trade-offs.",
        )
        learning = LearningMachine(
            decision_log=DecisionLogConfig(mode=LearningMode.AGENTIC)
        )
        team = Team(
            name="Architecture Review Board",
            model="openai:gpt-6.1-terra",
            members=[solutions_architect, cost_analyst],
            db=db,
            learning=learning,
            instructions="""\
Ask the architect and cost analyst to compare the options.
Use log_decision for each recommendation. Include reasons and alternatives.
""",
        )

        user_id = "grace"

        for session_id, message in (
            (
                "introduction",
                "For a sample analytics service, compare ClickHouse and PostgreSQL for 100,000 events per second. Log your recommendation.",
            ),
            (
                "follow-up",
                "For that analytics service, compare Redis and Memcached for a five-minute cache. Log your recommendation.",
            ),
        ):
            print(message)
            result = team.run(message, user_id=user_id, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            saved = learning.recall(user_id=user_id, session_id=session_id)
            print("Tools used", [tool.tool_name for tool in result.tools or []])
            decisions = saved.get("decision_log")
            if not decisions:
                print("No decision recorded yet.")
            for entry in decisions or []:
                print(entry.decision, entry.reasoning, entry.alternatives)
