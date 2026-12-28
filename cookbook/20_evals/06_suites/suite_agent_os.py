"""Serve the math suite locally and list it at http://localhost:7777/eval-suites."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval import Case, EvalSuite
from agno.os import AgentOS
from agno.tools.calculator import CalculatorTools


def create_app():
    db = SqliteDb(db_file="tmp/evals/agentos.db")

    agent = Agent(
        id="math-tutor",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[CalculatorTools()],
        instructions="Use the calculator tools for any arithmetic.",
    )

    suite = EvalSuite(
        id="math-tutor-quality",
        name="Math tutor quality",
        judge_model="openai:gpt-6.1-terra",
        cases=(
            Case(
                name="factorial_uses_calculator",
                agent=agent,
                input="What is 10! (ten factorial)?",
                tags=("smoke",),
                criteria="States that 10! equals 3628800.",
                expected_tool_calls=("factorial",),
            ),
            Case(
                name="explains_compound_interest",
                agent=agent,
                input="Explain compound interest in one short paragraph.",
                criteria="Explains that interest is earned on both the principal and previously earned interest.",
            ),
        ),
    )

    agent_os = AgentOS(agents=[agent], evals=[suite], db=db, telemetry=False)
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
