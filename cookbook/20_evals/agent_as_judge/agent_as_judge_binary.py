"""Ask a judge for a yes-or-no decision about a reply’s tone."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/evals/agent_as_judge_binary.db")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions="You are a customer service agent. Respond professionally.",
        db=db,
    )

    evaluation = AgentAsJudgeEval(
        telemetry=False,
        model=OpenAIResponses(id="gpt-6.1-terra"),
        name="Professional Tone Check",
        criteria="Response must maintain professional tone without informal language or slang",
        db=db,
    )

    response = agent.run("I need help with my account")
    response.raise_for_status()
    result = evaluation.run(
        input="I need help with my account",
        output=str(response.content),
        print_results=True,
        print_summary=True,
    )
    if result and result.results:
        print(f"Result: {'PASSED' if result.results[0].passed else 'FAILED'}")
    else:
        print("No verdict returned.")
