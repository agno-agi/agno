"""Record an engineering decision and attach its outcome in another session."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import DecisionLogConfig, LearningMachine

db = SqliteDb(db_file="tmp/learning/09_02_record_outcomes.db")

agent = Agent(
    id="outcome-logger",
    name="Outcome Logger",
    model="openai:gpt-6.1-terra",
    db=db,
    learning=LearningMachine(
        decision_log=DecisionLogConfig(),
    ),
    instructions="""\
You are an engineering advisor.
When you make a recommendation, log it as a decision with your reasoning.
When told how a past recommendation worked out: first call search_decisions to find that decision and its id, then call record_outcome with that id. Never ask the user for a decision id.
""",
)


if __name__ == "__main__":
    agent.print_response(
        "Should we use Postgres or DynamoDB for the new billing service? "
        "We need transactions and our team knows SQL.",
        session_id="s1",
        stream=True,
    )

    agent.print_response(
        "Update: we went with your Postgres recommendation and the migration "
        "went smoothly. Record that outcome.",
        session_id="s2",
        stream=True,
    )

    print("Decisions and outcomes")
    agent.learning_machine.decision_log_store.print(agent_id="outcome-logger")
