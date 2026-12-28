"""Record an engineering decision and attach its outcome in a second session."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import DecisionLogConfig, LearningMachine

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/09_02_record_outcomes.db")
    learning = LearningMachine(decision_log=DecisionLogConfig())
    agent = Agent(
        id=f"outcome-logger-{uuid4().hex}",
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
        instructions="""\
Record database recommendations with log_decision. Include the reasons and alternatives.
For a follow-up, use search_decisions to find the matching ID before calling record_outcome.
""",
    )

    for session_id, message in (
        (
            "s1",
            "We need transactions for billing and know SQL. Record our choice of Postgres over DynamoDB.",
        ),
        ("s2", "The billing migration to Postgres went smoothly. Record that outcome."),
    ):
        result = agent.run(message, session_id=session_id)
        result.raise_for_status()
        print(result.content)
        print("Tools used", [tool.tool_name for tool in result.tools or []])

    decisions = learning.recall(agent_id=agent.id).get("decision_log")
    if not decisions:
        print("No decision recorded for this agent.")
    for entry in decisions or []:
        print(entry.decision, entry.reasoning, entry.outcome)
