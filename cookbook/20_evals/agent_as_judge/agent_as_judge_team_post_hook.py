"""Evaluate a team response automatically after the team finishes."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.models.openai import OpenAIResponses
from agno.team import Team

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/evals/agent_as_judge_team_post_hook.db")

    agent_as_judge_eval = AgentAsJudgeEval(
        telemetry=False,
        name="Team Response Quality",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        criteria="Explain the key idea in plain language and include one helpful analogy.",
        scoring_strategy="numeric",
        threshold=7,
        db=db,
    )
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
        post_hooks=[agent_as_judge_eval],
        db=db,
    )

    response = research_team.run("Explain quantum computing")
    response.raise_for_status()
    print(response.content)

    print("Evaluation Results:")
    eval_runs = db.get_eval_runs()
    if eval_runs:
        latest = eval_runs[0]
        if latest.eval_data and latest.eval_data.get("results"):
            result = latest.eval_data["results"][0]
            print(f"Score: {result.get('score', 'N/A')}/10")
            print(f"Status: {'PASSED' if result.get('passed') else 'FAILED'}")
            print(f"Reason: {result.get('reason', 'N/A')[:200]}...")
