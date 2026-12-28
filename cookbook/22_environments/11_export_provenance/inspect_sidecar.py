"""Trace each exported answer back to its task, attempt and score."""

import argparse
import json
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
        with TemporaryDirectory() as directory:
            path = Path(directory) / "train.jsonl"
            to_sft_jsonl(zone, path)
            metadata = json.loads(
                path.with_suffix(".jsonl.meta.json").read_text(encoding="utf-8")
            )
            print("Export settings:", metadata["options"])
            tasks = {str(item.task.id): item for item in zone.task_results}

            # The exporter writes one provenance entry per conversation, in order.
            with path.open(encoding="utf-8") as conversations:
                for line, entry in zip(conversations, metadata["lines"], strict=True):
                    task = tasks[str(entry["task_id"])]
                    attempt = task.attempts[entry["attempt_index"]]
                    answer = json.loads(line)["messages"][-1]["content"]
                    print("Question:", task.task.input)
                    print(
                        "Task:", task.task.id, "Attempt index:", entry["attempt_index"]
                    )
                    print("Answer:", answer, "Score:", entry["score"])
                    print(
                        "Passed:", attempt.score.passed if attempt.score else "unscored"
                    )
