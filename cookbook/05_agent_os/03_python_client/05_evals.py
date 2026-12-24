"""Run one evaluation at a time against _server.py.

Start the server with OPENAI_API_KEY. With no arguments, check the
calculator call. Try --help for suite, accuracy and cancellation examples.
"""

import argparse
import asyncio

from agno.client import AgentOSClient
from agno.db.schemas.evals import EvalType
from agno.os.routers.evals.schemas import EvalSchema, EvalSuiteCaseInput

BASE_URL = "http://127.0.0.1:7778"
AGENT_ID = "assistant"
SUITE_ID = "assistant-quality"


def outcome(eval_data: dict) -> str:
    """The suite status and pass count from a suite run's eval data."""
    summary = eval_data["summary"]
    return f"{summary['status']}, {summary['passed']} of {summary['total']} passed"


async def wait_for_suite(
    client: AgentOSClient, run: EvalSchema, attempts: int = 60
) -> EvalSchema:
    """Poll a background run at most once per second."""
    for _ in range(attempts):
        if run.eval_data["summary"]["status"] != "RUNNING":
            return run
        await asyncio.sleep(1)
        run = await client.get_eval_run(run.id)
    if run.eval_data["summary"]["status"] == "RUNNING":
        raise TimeoutError(
            f"Eval suite {run.id} is still running. Check it again with get_eval_run()."
        )
    return run


async def run_suite(client: AgentOSClient, mode: str) -> None:
    suites = await client.list_eval_suites()
    print("Registered suites:", [suite.id for suite in suites])
    if mode == "posted":
        run = await client.run_eval_suite_from_body(
            name="Posted checks",
            cases=[
                EvalSuiteCaseInput(
                    name="adds",
                    agent_id=AGENT_ID,
                    input="Use the calculator to add 2 and 3.",
                    expected_tool_calls=["add"],
                )
            ],
        )
    elif mode == "smoke":
        run = await client.run_eval_suite(SUITE_ID, tag="smoke")
    else:
        suite = await client.get_eval_suite(SUITE_ID)
        print(f"{suite.name}: {len(suite.cases)} cases")
        run = await client.run_eval_suite(SUITE_ID, background=True)
        print("Background run:", run.id)
        if mode == "cancel" and run.eval_data["summary"]["status"] == "RUNNING":
            await client.cancel_eval_run(run.id)
        run = await wait_for_suite(client, run, attempts=120)

    print(f"Suite {run.id}: {outcome(run.eval_data)}")


async def main(mode: str) -> None:
    client = AgentOSClient(base_url=BASE_URL, timeout=180)

    if mode == "accuracy":
        result = await client.run_eval(
            eval_type=EvalType.ACCURACY,
            input_text="What is 2 + 2?",
            agent_id=AGENT_ID,
            expected_output="4",
        )
    elif mode == "reliability":
        result = await client.run_eval(
            eval_type=EvalType.RELIABILITY,
            input_text="Use the calculator to multiply 10 by 5.",
            agent_id=AGENT_ID,
            expected_tool_calls=["multiply"],
            expected_tool_call_arguments={"multiply": {"a": 10, "b": 5}},
        )
    else:
        await run_suite(client, mode)
        return

    if result is None:
        raise RuntimeError("The evaluation returned no result.")
    # Read the exact run we just created, even if other evaluations finish later.
    detail = await client.get_eval_run(result.id)
    print(f"{detail.eval_type.value} evaluation: {detail.id}")
    if mode == "accuracy" and not detail.eval_data.get("results"):
        raise RuntimeError("No accuracy score was recorded. Check the server logs.")
    print(detail.eval_data)

    runs = await client.list_eval_runs(agent_id=AGENT_ID, eval_types=[detail.eval_type])
    print("Results on this page:", len(runs.data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        nargs="?",
        default="reliability",
        choices=["reliability", "accuracy", "smoke", "background", "cancel", "posted"],
    )
    asyncio.run(main(parser.parse_args().mode))
