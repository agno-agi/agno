"""Grade a product answer using explicit requirements for units and variants."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/evals/agent_as_judge_guidelines.db")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions="Use the supplied sample specifications. Include units for both variants.",
        db=db,
    )

    evaluation = AgentAsJudgeEval(
        telemetry=False,
        name="Product Info Quality",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        criteria="Response should be informative, well-formatted, and accurate for product specifications",
        scoring_strategy="numeric",
        threshold=8,
        additional_guidelines=[
            "Must include specific numbers with proper units (mph)",
            "Should provide context for different model variants if applicable",
            "Information should be technically accurate and complete",
        ],
        db=db,
    )

    question = "What are the top speeds for the two bicycles? The sample specs list 20 mph for City and 28 mph for Trail."
    response = agent.run(question)
    response.raise_for_status()
    print("Product answer:", response.content)

    result = evaluation.run(input=question, output=str(response.content))
    if not result or not result.results:
        raise RuntimeError("The judge returned no verdict.")
    grade = result.results[0]
    print(f"Score: {grade.score}/10. Target: {evaluation.threshold}/10.")
    print("Meets the criteria:" if grade.passed else "Needs revision:", grade.reason)
    if db.get_eval_run(result.run_id) is None:
        raise RuntimeError("The evaluation was not saved.")
    print("Saved evaluation:", result.run_id)
