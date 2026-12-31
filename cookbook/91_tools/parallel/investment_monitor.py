"""Choose an existing investment monitor and read its latest events."""

import json
from argparse import ArgumentParser
from os import environ

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--events",
        metavar="MONITOR_ID",
        help="Read the latest five events from one monitor.",
    )
    args = parser.parse_args()

    if not environ.get("PARALLEL_API_KEY"):
        raise SystemExit("Set PARALLEL_API_KEY before running this example.")

    from agno.tools.parallel import ParallelTools

    tools = ParallelTools(
        enable_search=False, enable_extract=False, enable_monitor=True
    )
    if args.events:
        response = json.loads(tools.get_monitor_events(args.events, limit=5))
    else:
        response = json.loads(tools.list_monitors())

    if "error" in response:
        raise SystemExit(response["error"])
    if args.events:
        print(
            json.dumps(response["events"], indent=2)
            if response["events"]
            else "No changes reported yet."
        )
    else:
        for monitor in response["monitors"]:
            print(
                monitor["monitor_id"],
                monitor.get("query", monitor["type"]),
                monitor["status"],
            )
        if response["monitors"]:
            print("Choose a monitor and run again with --events MONITOR_ID.")
        else:
            print("No monitors found in this account.")
    if response["has_more"]:
        print("Showing only the first page of results.")
