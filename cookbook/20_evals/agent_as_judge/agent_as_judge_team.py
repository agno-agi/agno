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

    response = research_team.run("Explain quantum computing")
    response.raise_for_status()
    evaluation.run(
        input="Explain quantum computing",
        output=str(response.content),
        print_results=True,
        print_summary=True,
    )

    print("Database Results:")
    eval_runs = db.get_eval_runs()
    print(f"Total evaluations stored: {len(eval_runs)}")
    if eval_runs:
        latest = eval_runs[0]
        print(f"Run ID: {latest.run_id}")
        print(f"Team: {research_team.name}")
