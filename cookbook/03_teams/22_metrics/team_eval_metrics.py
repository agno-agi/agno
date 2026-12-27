"""Separate the team's model usage from the cost of judging its answer."""

from agno.agent import Agent
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.models.openai import OpenAIResponses
from agno.team import Team

if __name__ == "__main__":
    judge = AgentAsJudgeEval(
        name="Quality Check",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        criteria="The answer explains energy conservation in one sentence using an everyday example.",
        scoring_strategy="binary",
    )
    researcher = Agent(
        name="Researcher",
        model="openai:gpt-6.1-terra",
        role="Suggest a familiar example of energy conservation.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[researcher],
        post_hooks=[judge],
        instructions="Ask Researcher for an example. Explain it in one sentence.",
    )
    result = team.run("Explain conservation of energy in everyday life.")
    result.raise_for_status()
    print(result.content)
    if result.metrics:
        print("Leader and evaluator tokens:", result.metrics.total_tokens)
        details = result.metrics.details or {}
        for role in ("model", "eval_model"):
            for model in details.get(role, []):
                print(role, model.id, model.total_tokens)
        if not details.get("eval_model"):
            print("No evaluator usage was recorded.")
