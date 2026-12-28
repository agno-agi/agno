"""See which attempts survive the default export filter."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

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
    args = parser.parse_args()
    result = EnvironmentRunResult.load(args.baseline)
    zone = result.learning_zone()
    if not zone.task_results:
        print("No task had both a pass and a failure. Skipping export.")
    else:
        for item in zone.task_results:
            print(
                item.task.id,
                "passed",
                item.n_passed,
                "of",
                item.n_scored,
                "scored attempts",
            )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "passed.jsonl"
            report = to_sft_jsonl(zone, path)
            print("Failed attempts skipped:", report.n_skipped_failed)
            print("Conversations written:", report.n_written)
            print(path.read_text(encoding="utf-8").strip())
