"""Score the explanation of a calculation, including the intermediate steps."""

from agno.agent import Agent
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.models.openai import OpenAIResponses
from agno.tools.calculator import CalculatorTools

agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[CalculatorTools()],
    instructions="Use the calculator tools and show each intermediate result.",
)

evaluation = AgentAsJudgeEval(
    telemetry=False,
    name="Calculator Tool Usage Quality",
    model=OpenAIResponses(id="gpt-6.1-terra"),
    criteria="Response should clearly explain the calculation process, show intermediate steps, and present the final answer in a user-friendly way",
    scoring_strategy="numeric",
    threshold=7,
)

if __name__ == "__main__":
    response = agent.run("What is 15 * 23 + 47?")
    response.raise_for_status()
    evaluation.run(
        input="What is 15 * 23 + 47?",
        output=str(response.content),
        print_results=True,
    )
