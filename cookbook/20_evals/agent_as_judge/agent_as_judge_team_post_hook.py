"""Read the score saved by a post-hook on a sync or async team."""

import argparse
import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.models.openai import OpenAIResponses
from agno.team import Team

QUESTION = "Explain quantum computing with one simple analogy."


def build_team(db: SqliteDb | AsyncSqliteDb) -> Team:
    judge = AgentAsJudgeEval(
        name="Team Response Quality",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        criteria="Explain the key idea in plain language and include one helpful analogy.",
        scoring_strategy="numeric",
        threshold=7,
        db=db,
        telemetry=False,
    )
    researcher = Agent(
        name="Researcher",
        role="Outline the key idea and suggest an analogy.",
        model="openai:gpt-6.1-terra",
    )
    writer = Agent(
        name="Writer",
        role="Write a concise explanation for a beginner.",
        model="openai:gpt-6.1-terra",
    )
    return Team(
        # Filter the saved evaluation by this team, even on repeat runs.
        id=str(uuid4()),
        name="Research Team",
        model="openai:gpt-6.1-terra",
        members=[researcher, writer],
        instructions="""\
Ask the researcher for the key idea and an analogy.
Have the writer turn them into a concise explanation.
""",
        post_hooks=[judge],
        db=db,
    )


def show_review(answer, records) -> None:
    print("Answer:", answer)
    grades = records[0].eval_data.get("results") if records else None
    if not grades:
        raise RuntimeError("No grade was saved for this response.")
    grade = grades[0]
    print(f"Score: {grade['score']}/10. Target: 7/10.")
    print(
        "Meets the target:" if grade["passed"] else "Needs revision:", grade["reason"]
    )


async def run_async() -> None:
    db = AsyncSqliteDb(db_file="tmp/evals/agent_as_judge_team_post_hook_async.db")
    try:
        team = build_team(db)
        response = await team.arun(QUESTION)
        response.raise_for_status()
        records = await db.get_eval_runs(team_id=team.id)
        show_review(response.content, records)
    finally:
        await db.db_engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        dest="use_async",
        action="store_true",
        help="Use arun and async SQLite.",
    )
    args = parser.parse_args()
    if args.use_async:
        asyncio.run(run_async())
    else:
        db = SqliteDb(db_file="tmp/evals/agent_as_judge_team_post_hook.db")
        team = build_team(db)
        response = team.run(QUESTION)
        response.raise_for_status()
        records = db.get_eval_runs(team_id=team.id)
        show_review(response.content, records)
