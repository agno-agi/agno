"""Skip file creation when every selected task has a perfect score."""

import argparse
from dataclasses import replace
from pathlib import Path
from tempfile import mkdtemp

from agno.environments import EnvironmentRunResult, to_sft_jsonl

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "baseline",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1] / "data" / "sample_rollouts.json",
        help="A trusted file saved with EnvironmentRunResult.save().",
    )
    parser.add_argument(
        "--all-tasks", action="store_true", help="Include tasks with misses as well."
    )
    args = parser.parse_args()
    result = EnvironmentRunResult.load(args.baseline)
    if not args.all_tasks:
        perfect = tuple(item for item in result.task_results if item.pass_rate == 1)
        result = replace(result, task_results=perfect)
    print("Tasks considered:", len(result.task_results))
    zone = result.learning_zone()
    if not zone.task_results:
        print("No mixed results. No dataset or sidecar was created.")
    else:
        output = Path(mkdtemp(prefix="agno-export-")) / "train.jsonl"
        report = to_sft_jsonl(zone, output)
        print("Conversations written:", report.n_written, output)
