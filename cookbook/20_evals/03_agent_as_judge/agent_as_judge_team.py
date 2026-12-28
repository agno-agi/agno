"""Judge a team’s summary and inspect the saved evaluation."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.models.openai import OpenAIResponses
from agno.team import Team

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/evals/agent_as_judge_team.db")

    researcher = Agent(
        name="Researcher",
        role="Outline the key ideas and provide a simple analogy.",
        model="openai:gpt-6.1-terra",
    )
    writer = Agent(
        name="Writer",
        role="Write clear and concise summaries",
        model="openai:gpt-6.1-terra",
    )
    research_team = Team(
        name="Research Team",
        model="openai:gpt-6.1-terra",
        members=[researcher, writer],
        instructions="""\
Ask the researcher for the key ideas and an analogy.
Have the writer turn them into a concise explanation.
""",
        db=db,
    )

    evaluation = AgentAsJudgeEval(
        telemetry=False,
        name="Team Response Quality",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        criteria="Explain the key idea in plain language and include one helpful analogy.",
        scoring_strategy="binary",
        db=db,
    )

    question = "Explain quantum computing."
    response = research_team.run(question)
    response.raise_for_status()
    print("Team answer:", response.content)

    result = evaluation.run(input=question, output=str(response.content))
    if not result or not result.results:
        raise RuntimeError("The judge returned no verdict.")
    grade = result.results[0]
    print("Meets the criteria:" if grade.passed else "Needs revision:", grade.reason)
    if db.get_eval_run(result.run_id) is None:
        raise RuntimeError("The evaluation was not saved.")
    print("Saved evaluation:", result.run_id)
