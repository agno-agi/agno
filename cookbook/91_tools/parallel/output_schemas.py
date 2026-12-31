"""Compare four ways to specify a Parallel research result."""

import json
from argparse import ArgumentParser
from os import environ

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--format", choices=("text", "json", "description", "auto"), default="json"
    )
    parser.add_argument(
        "--submit", action="store_true", help="Start one paid research task."
    )
    args = parser.parse_args()

    query = "Which year was the Python Software Foundation founded?"
    formats: dict[str, dict | str] = {
        "text": {"type": "text"},
        "description": "Return the year and the URL of the primary source.",
        "auto": {"type": "auto"},
        "json": {
            "type": "json",
            "json_schema": {
                "type": "object",
                "properties": {"year": {"type": "integer"}},
                "required": ["year"],
                "additionalProperties": False,
            },
        },
    }
    schema = formats[args.format]
    processor = "pro" if args.format == "auto" else "base"
    print("Processor:", processor)
    if not args.submit:
        print(query)
        print(json.dumps(schema, indent=2))
        print("Preview only. Add --submit to start a paid Parallel task.")
        raise SystemExit(0)

    if not environ.get("PARALLEL_API_KEY"):
        raise SystemExit("Set PARALLEL_API_KEY before running this example.")

    from agno.tools.parallel import ParallelTools

    tools = ParallelTools(
        enable_search=False,
        enable_extract=False,
        enable_task=True,
        default_processor=processor,
        default_output_schema=schema,
    )
    response = json.loads(tools.create_task(query))
    if "error" in response:
        raise SystemExit(response["error"])
    print("Run ID:", response["run_id"])
    print("Status:", response["status"])
