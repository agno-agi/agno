"""Estimate the cost of labeling 100,000 reviews using a sample of 30.

Only successful responses contribute usage. Replace the example prices with
your own rates. Retries and changes in review length can affect the total.
"""

import asyncio
import time
from collections import Counter

from _reviews import CONCURRENCY
from label_concurrently import label_batch
from rich.pretty import pprint

# Illustrative Gemini prices per million tokens from the July 2026 example.
INPUT_PRICE_PER_1M = 1.50
OUTPUT_PRICE_PER_1M = 9.00
BATCH_DISCOUNT = 0.5
PROJECTION_ROWS = 100_000


async def main() -> None:
    wall_start = time.perf_counter()
    results = await label_batch()
    wall_clock = time.perf_counter() - wall_start
    pprint({"label_counts": dict(Counter(row["label"] for row in results))})

    n = len(results)
    usage = [
        row["metrics"]
        for row in results
        if row["metrics"] and row["metrics"].input_tokens
    ]
    with_metrics = len(usage)
    if with_metrics != n:
        print(
            f"Usage available for {with_metrics} of {n} rows. Skipping cost projection."
        )
        return
    total_input = sum(m.input_tokens for m in usage)
    total_output = sum(m.output_tokens for m in usage)
    total_reasoning = sum(m.reasoning_tokens for m in usage)
    print("token accounting:")
    pprint(
        {
            "rows_labeled": n,
            "rows_with_metrics": with_metrics,
            "input_tokens": {
                "total": total_input,
                "per_row": round(total_input / n, 1),
            },
            "output_tokens": {
                "total": total_output,
                "per_row": round(total_output / n, 1),
            },
            "reasoning_tokens": {
                "total": total_reasoning,
                "per_row": round(total_reasoning / n, 1),
            },
        }
    )

    # Thinking tokens are billed at the output rate.
    billable_output = total_output + total_reasoning
    run_cost = (
        total_input / 1_000_000 * INPUT_PRICE_PER_1M
        + billable_output / 1_000_000 * OUTPUT_PRICE_PER_1M
    )
    per_row_cost = run_cost / n
    projected = per_row_cost * PROJECTION_ROWS
    print()
    print(f"wall clock: {wall_clock:.1f}s for {n} rows at concurrency {CONCURRENCY}")
    print(
        f"estimated cost this run: ${run_cost:.4f} "
        f"(${per_row_cost * 1000:.3f} per 1000 rows, sample prices)"
    )
    print(
        f"projected {PROJECTION_ROWS:,} rows: ${projected:.2f} interactive, "
        f"${projected * BATCH_DISCOUNT:.2f} via the batch API"
    )


if __name__ == "__main__":
    asyncio.run(main())
