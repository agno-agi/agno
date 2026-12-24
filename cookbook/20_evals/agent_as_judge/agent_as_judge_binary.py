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
        criteria="The reply should sound professional and avoid slang.",
        scoring_strategy="binary",
        db=db,
    )

    question = "I need help with my account."
    response = agent.run(question)
    response.raise_for_status()
    print("Reply:", response.content)

    result = evaluation.run(input=question, output=str(response.content))
    if not result or not result.results:
        raise RuntimeError("The judge returned no verdict.")
    verdict = result.results[0]
    print("Professional tone:", "yes" if verdict.passed else "no")
    print("Reason:", verdict.reason)
