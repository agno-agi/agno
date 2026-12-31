"""Ask the agent to log a recommendation and compare the alternatives."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import DecisionLogConfig, LearningMachine, LearningMode

db = SqliteDb(db_file="tmp/learning/09_01_basic_decision_log.db")


agent = Agent(
    id="decision-logger",
    name="Decision Logger",
    model="openai:gpt-6.1-terra",
    db=db,
    learning=LearningMachine(
        decision_log=DecisionLogConfig(
            mode=LearningMode.AGENTIC,
            enable_agent_tools=True,
            agent_can_save=True,
            agent_can_search=True,
        ),
    ),
    instructions="""\
Record your recommendation with log_decision.
Include the reasons for your choice and the alternatives you considered.
""",
)

if __name__ == "__main__":
    agent.print_response(
        "I need help choosing between Python and JavaScript for a web scraping project. What would you recommend?",
        session_id="session-001",
        stream=True,
    )

    decision_store = agent.learning_machine.decision_log_store
    if decision_store:
        decision_store.print(agent_id="decision-logger", limit=5)
