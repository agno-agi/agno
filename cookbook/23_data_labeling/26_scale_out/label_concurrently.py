"""Label 30 reviews with up to eight requests in flight and compare elapsed times."""

import asyncio
import time
from collections import Counter

from _reviews import CONCURRENCY, ROWS, classify
from rich.pretty import pprint


async def label_batch() -> list[dict]:
    slots = asyncio.Semaphore(CONCURRENCY)
    completed = 0

    async def label_row(row: dict) -> dict:
        nonlocal completed
        async with slots:
            # Measure the request and retries, excluding time waiting for a slot.
            start = time.perf_counter()
            run = await classify(row)
            latency = time.perf_counter() - start
        completed += 1
        if completed % 10 == 0:
            print(f"labeled {completed}/{len(ROWS)} rows")
        return {
            **row,
            "label": run.content.label,
            "latency": latency,
            "metrics": run.metrics,
        }

    return await asyncio.gather(*(label_row(row) for row in ROWS))


async def main() -> None:
    start = time.perf_counter()
    results = await label_batch()
    wall_clock = time.perf_counter() - start
    pprint([{k: row[k] for k in ("id", "text", "label")} for row in results[:2]])
    pprint({"label_counts": dict(Counter(row["label"] for row in results))})

    sequential_estimate = sum(row["latency"] for row in results)
    print(f"labeled {len(results)} rows at concurrency {CONCURRENCY}")
    print(f"wall clock: {wall_clock:.1f}s")
    print(f"mean per-row latency: {sequential_estimate / len(results):.2f}s")
    print(f"sequential estimate: {sequential_estimate:.1f}s")
    print(f"estimated speedup: {sequential_estimate / wall_clock:.1f}x")


if __name__ == "__main__":
    asyncio.run(main())
