"""Grade a technical explanation and flag answers below the requested threshold."""

import argparse
import asyncio

from agno.agent import Agent
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.eval.agent_as_judge import (
    AgentAsJudgeEval,
    AgentAsJudgeEvaluation,
    AgentAsJudgeResult,
)
from agno.models.openai import OpenAIResponses

QUESTION = "Explain what an API is to a beginner in two sentences."


def flag_for_revision(grade: AgentAsJudgeEvaluation) -> None:
    print("Needs revision:", grade.reason)


def build_judge(db: SqliteDb | AsyncSqliteDb, threshold: int) -> AgentAsJudgeEval:
    return AgentAsJudgeEval(
        name="Explanation Quality",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        criteria="Explain what an API does in plain language and include one everyday example.",
        scoring_strategy="numeric",
        threshold=threshold,
        on_fail=flag_for_revision,
        db=db,
        telemetry=False,
    )


def show_grade(result: AgentAsJudgeResult | None, threshold: int) -> None:
    if not result or not result.results:
        raise RuntimeError("The judge returned no grade.")
    grade = result.results[0]
    print("Answer:", grade.output)
    print(f"Score: {grade.score}/10. Target: {threshold}/10.")
    if grade.passed:
        print("Meets the target:", grade.reason)
    print("Evaluation ID:", result.run_id)


async def run_async() -> None:
    db = AsyncSqliteDb(db_file="tmp/evals/agent_as_judge_async.db")
    try:
        agent = Agent(model="openai:gpt-6.1-terra", db=db)
        judge = build_judge(db, threshold=10)
        answer = await agent.arun(QUESTION)
        answer.raise_for_status()
        result = await judge.arun(input=QUESTION, output=str(answer.content))
        show_grade(result, judge.threshold)
    finally:
        await db.db_engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        dest="use_async",
        action="store_true",
        help="Run asynchronously with a 10/10 target.",
    )
    args = parser.parse_args()
    if args.use_async:
        asyncio.run(run_async())
    else:
        db = SqliteDb(db_file="tmp/evals/agent_as_judge_sync.db")
        writer = Agent(model="openai:gpt-6.1-terra", db=db)
        judge = build_judge(db, threshold=7)
        answer = writer.run(QUESTION)
        answer.raise_for_status()
        result = judge.run(input=QUESTION, output=str(answer.content))
        show_grade(result, judge.threshold)
