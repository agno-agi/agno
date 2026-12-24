"""Save the outcome of a factorial tool check and read it from SQLite."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.reliability import ReliabilityEval
from agno.tools.calculator import CalculatorTools

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/evals/reliability.db")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[CalculatorTools()],
        instructions="Use the calculator tools for each operation in the order requested.",
    )

    response = agent.run("Calculate 10 factorial.")
    response.raise_for_status()
    evaluation = ReliabilityEval(
        telemetry=False,
        name="Check the factorial tool",
        agent_response=response,
        expected_tool_calls=["factorial"],
        db=db,
    )
    evaluation.run(print_results=True)

    for record in db.get_eval_runs(limit=1):
        print("Saved evaluation", record.run_id, record.name)
