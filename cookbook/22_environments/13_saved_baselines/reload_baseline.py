"""Read a baseline in a new process without rerunning the agent."""

import argparse
from pathlib import Path

from agno.environments import EnvironmentRunResult

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "baseline",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1] / "data" / "sample_rollouts.json",
        help="A trusted file saved with EnvironmentRunResult.save().",
    )
    args = parser.parse_args()
    result = EnvironmentRunResult.load(args.baseline)
    print("Baseline:", args.baseline)
    print("Attempts:", result.n_attempts)
    print("Pass rate:", result.pass_rate)
    print("Environment:", result.env_fingerprint)
    print("Policy:", result.policy_fingerprint)
    for task in result.task_results:
        print(
            task.task.id,
            "passed",
            task.n_passed,
            "of",
            task.n_scored,
            "scored attempts",
        )
