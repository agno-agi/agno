"""Run accuracy and reliability evaluations and eval suites through AgentOS.

The reliability case verifies the assistant calls the calculator's
``multiply`` tool with the expected arguments. The suite part lists and runs
the server's registered suite, once in the background and once cancelled, and
runs cases posted in the request.

Prerequisites: start ``_server.py`` and set OPENAI_API_KEY.
Run: .venvs/demo/bin/python cookbook/05_agent_os/03_python_client/05_evals.py
Try: compare the stored accuracy, reliability and suite result payloads.
"""

import asyncio

from agno.client import AgentOSClient
from agno.db.schemas.evals import EvalType
from agno.os.routers.evals.schemas import EvalSchema, EvalSuiteCaseInput

BASE_URL = "http://localhost:7778"
AGENT_ID = "assistant"
SUITE_ID = "assistant-quality"


# ---------------------------------------------------------------------------
# Create the Client
# ---------------------------------------------------------------------------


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


async def run_eval_suites(client: AgentOSClient) -> None:
    """List and run the registered suite, in the background and cancelled, then run posted cases."""
    suites = await client.list_eval_suites()
    print(f"Registered suites: {[suite.id for suite in suites]}")
    suite = await client.get_eval_suite(SUITE_ID)
    print(f"{suite.name}: {len(suite.cases)} cases")

    smoke = await client.run_eval_suite(SUITE_ID, tag="smoke")
    print(f"Smoke run {smoke.id}: {outcome(smoke.eval_data)}")

    background = await client.run_eval_suite(SUITE_ID, background=True)
    background = await wait_for_suite(client, background, attempts=120)
    print(f"Background run {background.id}: {outcome(background.eval_data)}")

    # A fast run can finish before the cancellation request arrives.
    cancel_target = await client.run_eval_suite(SUITE_ID, background=True)
    if cancel_target.eval_data["summary"]["status"] == "RUNNING":
        await client.cancel_eval_run(cancel_target.id)
        cancel_target = await wait_for_suite(client, cancel_target, attempts=30)
    print(
        f"Cancellation example {cancel_target.id}: {outcome(cancel_target.eval_data)}"
    )

    posted = await client.run_eval_suite_from_body(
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
    print(f"Posted run {posted.id}: {outcome(posted.eval_data)}")


async def run_evaluations() -> None:
    """Run two evaluations, list and fetch their stored results, then run the eval suites."""
    client = AgentOSClient(base_url=BASE_URL, timeout=180)

    accuracy = await client.run_eval(
        eval_type=EvalType.ACCURACY,
        input_text="What is 2 + 2?",
        agent_id=AGENT_ID,
        expected_output="4",
    )
    if accuracy is None:
        raise RuntimeError("Accuracy evaluation returned no result")
    print(f"Accuracy evaluation: {accuracy.id}")
    print(accuracy.eval_data)

    reliability = await client.run_eval(
        eval_type=EvalType.RELIABILITY,
        input_text="Use the calculator to multiply 10 by 5.",
        agent_id=AGENT_ID,
        expected_tool_calls=["multiply"],
        expected_tool_call_arguments={"multiply": {"a": 10, "b": 5}},
    )
    if reliability is None:
        raise RuntimeError("Reliability evaluation returned no result")
    print(f"Reliability evaluation: {reliability.id}")
    print(reliability.eval_data)

    eval_runs = await client.list_eval_runs(
        agent_id=AGENT_ID,
        eval_types=[EvalType.ACCURACY, EvalType.RELIABILITY],
    )
    print(f"Stored evaluations: {len(eval_runs.data)}")

    for run_id in (accuracy.id, reliability.id):
        detail = await client.get_eval_run(run_id)
        print(f"Fetched {detail.id}: {detail.eval_type.value}")

    await run_eval_suites(client)


# ---------------------------------------------------------------------------
# Run the Example
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(run_evaluations())
