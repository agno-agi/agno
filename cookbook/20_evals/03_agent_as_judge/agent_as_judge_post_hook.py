"""Read the score saved by a post-hook on a sync or async agent."""

import argparse
import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.models.openai import OpenAIResponses

QUESTION = "What is one benefit and one limitation of using solar power?"


def build_agent(db: SqliteDb | AsyncSqliteDb) -> Agent:
    judge = AgentAsJudgeEval(
        name="Response Quality",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        criteria="Give one benefit and one limitation of solar power in plain language.",
        scoring_strategy="numeric",
        threshold=7,
        db=db,
        telemetry=False,
    )
    return Agent(
        # A fresh ID keeps this hook's score separate from earlier runs.
        id=str(uuid4()),
        model="openai:gpt-6.1-terra",
        instructions="Give a balanced answer in two short sentences.",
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
    db = AsyncSqliteDb(db_file="tmp/evals/agent_as_judge_post_hook_async.db")
    try:
        agent = build_agent(db)
        response = await agent.arun(QUESTION)
        response.raise_for_status()
        records = await db.get_eval_runs(agent_id=agent.id)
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
        db = SqliteDb(db_file="tmp/evals/agent_as_judge_post_hook.db")
        agent = build_agent(db)
        response = agent.run(QUESTION)
        response.raise_for_status()
        records = db.get_eval_runs(agent_id=agent.id)
        show_review(response.content, records)
