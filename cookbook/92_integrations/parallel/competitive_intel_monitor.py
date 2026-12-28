"""Preview a daily monitor or inspect an existing one without starting another."""

import json
from argparse import ArgumentParser
from os import getenv

TOPIC = "New search and extraction features announced by Parallel at parallel.ai"


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--list", action="store_true", help="List active monitors.")
    action.add_argument(
        "--events", metavar="ID", help="Read changes detected by a monitor."
    )
    action.add_argument(
        "--create", action="store_true", help="Start a recurring paid monitor."
    )
    args = parser.parse_args()

    if not (args.list or args.events or args.create):
        print("Daily monitor preview:", TOPIC)
        print("No request made. Check --list before using --create.")
        raise SystemExit(0)

    if not getenv("PARALLEL_API_KEY"):
        parser.error("Set PARALLEL_API_KEY to use the Monitor API.")

    from agno.tools.parallel import ParallelTools

    monitors = ParallelTools(
        enable_search=False,
        enable_extract=False,
        enable_monitor=True,
        default_monitor_frequency="1d",
    )
    if args.create:
        result = monitors.create_monitor(query=TOPIC)
    elif args.events:
        result = monitors.get_monitor_events(monitor_id=args.events)
    else:
        result = monitors.list_monitors(status="active")

    if "error" in json.loads(result):
        raise SystemExit(
            "Monitor request failed. Check active monitors before retrying."
        )
    print(result)
    if args.create:
        print("Cancel this monitor in Parallel when you finish to stop future runs.")
