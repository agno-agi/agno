"""Submit a market research question and retrieve the answer in a later run."""

import json
from argparse import ArgumentParser
from os import environ

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--submit", action="store_true", help="Start one paid research task."
    )
    action.add_argument(
        "--result", metavar="RUN_ID", help="Wait for a task you already started."
    )
    args = parser.parse_args()
    query = "Compare two UK bike sharing services. Cite a public pricing page for each."

    if not (args.submit or args.result):
        print(query)
        print(
            "Use --submit to start a paid task or --result RUN_ID to read an existing one."
        )
        raise SystemExit(0)

    if not environ.get("PARALLEL_API_KEY"):
        raise SystemExit("Set PARALLEL_API_KEY before running this example.")

    from agno.tools.parallel import ParallelTools

    tools = ParallelTools(
        enable_search=False,
        enable_extract=False,
        enable_task=True,
        default_output_schema={"type": "text"},
        default_timeout=120,
    )
    if args.result:
        response = json.loads(tools.get_task_result(args.result))
    else:
        response = json.loads(tools.create_task(query))

    if "error" in response:
        raise SystemExit(response["error"])
    if args.result:
        print(json.dumps(response, indent=2))
    else:
        print("Run ID:", response["run_id"])
        print("Run again with --result and this ID to fetch the report.")
