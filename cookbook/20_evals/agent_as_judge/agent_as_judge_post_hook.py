"""Read the scores saved by synchronous and asynchronous evaluation hooks."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.models.openai import OpenAIResponses


def print_latest_result(eval_runs):
    if eval_runs:
        latest = eval_runs[0]
        if latest.eval_data and latest.eval_data.get("results"):
            result = latest.eval_data["results"][0]
            print(f"Score: {result.get('score', 'N/A')}/10")
            print(f"Status: {'PASSED' if result.get('passed') else 'FAILED'}")
            print(f"Reason: {result.get('reason', 'N/A')[:200]}...")


def main():
    sync_db = SqliteDb(db_file="tmp/evals/agent_as_judge_post_hook.db")

    sync_agent_as_judge_eval = AgentAsJudgeEval(
        telemetry=False,
        name="Response Quality Check",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        criteria="Response should be professional, well-structured, and provide balanced perspectives",
        scoring_strategy="numeric",
        threshold=7,
        db=sync_db,
    )

    sync_agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions="Provide professional and well-reasoned answers.",
        post_hooks=[sync_agent_as_judge_eval],
        db=sync_db,
    )

    async_db = AsyncSqliteDb(db_file="tmp/evals/agent_as_judge_post_hook_async.db")

    async_agent_as_judge_eval = AgentAsJudgeEval(
        telemetry=False,
        name="Response Quality Check",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        criteria="Response should be professional, well-balanced, and provide evidence-based perspectives",
        scoring_strategy="numeric",
        threshold=7,
        db=async_db,
    )

    async_agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions="Provide professional and well-reasoned answers.",
        post_hooks=[async_agent_as_judge_eval],
        db=async_db,
    )

    async def run_async_evaluation():
        async_response = await async_agent.arun(
            "What are the benefits of renewable energy?"
        )
        async_response.raise_for_status()
        print(async_response.content)

        print("Async Evaluation Results:")
        async_eval_runs = await async_db.get_eval_runs()
        print_latest_result(async_eval_runs)

    sync_response = sync_agent.run("What are the benefits of renewable energy?")
    sync_response.raise_for_status()
    print(sync_response.content)

    print("Evaluation Results:")
    sync_eval_runs = sync_db.get_eval_runs()
    print_latest_result(sync_eval_runs)

    asyncio.run(run_async_evaluation())


if __name__ == "__main__":
    main()
