"""Locate the export metadata beside the training conversations."""

import argparse
import json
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
    args = parser.parse_args()
    result = EnvironmentRunResult.load(args.baseline)
    zone = result.learning_zone()
    if not zone.task_results:
        print("No task had both a pass and a failure. Skipping export.")
    else:
        path = Path(mkdtemp(prefix="agno-provenance-")) / "train.jsonl"
        report = to_sft_jsonl(zone, path)
        sidecar = path.with_suffix(".jsonl.meta.json")
        metadata = json.loads(sidecar.read_text(encoding="utf-8"))
        print("Dataset:", path)
        print("Metadata:", sidecar)
        print("Conversations:", report.n_written)
        print("Environment:", metadata["env_fingerprint"])
        print("Policy:", metadata["policy_fingerprint"])
