"""Preview a daily product monitor or start one in your Parallel account."""

import json
from argparse import ArgumentParser
from os import environ

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--create", action="store_true", help="Start a recurring paid monitor."
    )
    args = parser.parse_args()
    query = "Report new product announcements from the official Raspberry Pi blog."
    print("Daily monitor:", query)
    if not args.create:
        print(
            "Preview only. Each --create starts a new paid monitor that runs until cancelled."
        )
        raise SystemExit(0)

    if not environ.get("PARALLEL_API_KEY"):
        raise SystemExit("Set PARALLEL_API_KEY before running this example.")

    from agno.tools.parallel import ParallelTools

    tools = ParallelTools(
        enable_search=False,
        enable_extract=False,
        enable_monitor=True,
        default_monitor_processor="lite",
        default_monitor_frequency="1d",
    )
    response = json.loads(tools.create_monitor(query))
    if "error" in response:
        raise SystemExit(response["error"])
    print("Monitor ID:", response["monitor_id"])
    print("Status:", response["status"])
    print("Cancel this monitor in your Parallel account when you finish.")
