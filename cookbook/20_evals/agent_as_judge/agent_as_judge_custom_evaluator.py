"""Use a strict evaluator to score a technical explanation out of ten."""

from agno.agent import Agent
from agno.eval.agent_as_judge import AgentAsJudgeEval

agent = Agent(
    model="openai:gpt-6.1-terra",
    instructions="Explain technical concepts simply.",
)

custom_evaluator = Agent(
    model="openai:gpt-6.1-terra",
    description="Strict technical evaluator",
    instructions="""\
Grade the technical accuracy and clarity of the supplied explanation from 1 to 10.
Reserve scores of eight or more for clear, accurate and complete explanations.
""",
)

evaluation = AgentAsJudgeEval(
    telemetry=False,
    name="Technical Accuracy",
    criteria="Explanation must be technically accurate and comprehensive",
    scoring_strategy="numeric",
    threshold=8,
    evaluator_agent=custom_evaluator,
)

if __name__ == "__main__":
    response = agent.run("What is machine learning?")
    response.raise_for_status()
    result = evaluation.run(
        input="What is machine learning?",
        output=str(response.content),
        print_results=True,
    )
    if result and result.results:
        print(f"Score: {result.results[0].score}/10")
        print(f"Passed: {result.results[0].passed}")
    else:
        print("No verdict returned.")
