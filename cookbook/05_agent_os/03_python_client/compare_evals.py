"""Compare the calculator check against a baseline on _server.py.

Set OPENAI_API_KEY before starting the server. The first run evaluates
the same smoke case twice. Reuse the printed baseline with --baseline ID.
"""

import argparse
import asyncio

from agno.client import AgentOSClient

SUITE = "assistant-quality"


async def main(baseline_id: str | None) -> None:
    client = AgentOSClient(base_url="http://127.0.0.1:7778", timeout=180)
    if not baseline_id:
        baseline = await client.run_eval_suite(SUITE, tag="smoke")
        baseline_id = baseline.id
    print("Baseline:", baseline_id)

    candidate = await client.run_eval_suite(
        SUITE, tag="smoke", baseline_run_id=baseline_id, background=True
    )
    print("Candidate:", candidate.id)

    for _ in range(120):
        report = await client.get_eval_run_comparison(candidate.id)
        summary = report.summary
        if summary.status != "RUNNING":
            print("Candidate status:", summary.status)
            print("Checks compared:", summary.comparable)
            print("Passed before:", summary.baseline_passed)
            print("Passed now:", summary.candidate_passed)
            return
        await asyncio.sleep(1)

    raise TimeoutError(f"Check {candidate.id} again with get_eval_run_comparison().")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", help="Run ID of an earlier smoke evaluation.")
    asyncio.run(main(parser.parse_args().baseline))
