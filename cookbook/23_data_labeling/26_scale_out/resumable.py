"""Save each sentiment label as it arrives and resume after 15 rows."""

import asyncio
import json
from pathlib import Path

from _reviews import CONCURRENCY, ROWS, Classification, classify
from rich.pretty import pprint

CHECKPOINT_PATH = Path(__file__).parent / "data" / "generated" / "labels.jsonl"


def load_checkpoint() -> dict[str, str]:
    """Match saved labels to the exact input so edited reviews aren't skipped."""
    if not CHECKPOINT_PATH.exists():
        return {}

    expected = {row["id"]: row["text"] for row in ROWS}
    saved = {}
    with CHECKPOINT_PATH.open(encoding="utf-8") as checkpoint:
        for line in checkpoint:
            if not line.endswith("\n"):
                raise ValueError(
                    "Incomplete checkpoint line. Inspect the file before resuming."
                )
            row = json.loads(line)
            key = row["id"]
            if key in saved or key not in expected or row["text"] != expected[key]:
                raise ValueError(
                    f"Checkpoint mismatch for {key}. Choose a fresh CHECKPOINT_PATH."
                )
            saved[key] = Classification.model_validate(row).label
    return saved


async def label_batch(rows: list[dict]) -> None:
    saved = load_checkpoint()
    todo = [row for row in rows if row["id"] not in saved]
    slots = asyncio.Semaphore(CONCURRENCY)

    async def label_row(row: dict) -> dict:
        async with slots:
            run = await classify(row)
            return {**row, "label": run.content.label}

    with CHECKPOINT_PATH.open("a", encoding="utf-8") as checkpoint:
        for index, task in enumerate(
            asyncio.as_completed([label_row(row) for row in todo]), start=1
        ):
            result = await task
            checkpoint.write(json.dumps(result) + "\n")
            checkpoint.flush()
            if index % 10 == 0:
                print(f"labeled {index}/{len(todo)} rows")
    print(
        f"wrote {len(todo)} rows, skipped {len(rows) - len(todo)} already labeled, "
        f"checkpoint now has {len(saved) + len(todo)}"
    )


async def main() -> None:
    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    print("Pass 1 simulates stopping after 15 reviews.")
    await label_batch(ROWS[:15])
    print("Pass 2 resumes with the full list.")
    await label_batch(ROWS)
    with CHECKPOINT_PATH.open(encoding="utf-8") as checkpoint:
        pprint([json.loads(next(checkpoint)) for _ in range(2)])


if __name__ == "__main__":
    asyncio.run(main())
