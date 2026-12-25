"""Describe one Amazon Redshift table using database credentials or IAM."""

from argparse import ArgumentParser
from contextlib import closing
from os import getenv

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("table", help="An existing table in the selected schema")
    parser.add_argument("--schema", default="public")
    parser.add_argument("--iam", action="store_true", help="Use AWS IAM authentication")
    args = parser.parse_args()
    required = ["OPENAI_API_KEY", "REDSHIFT_HOST", "REDSHIFT_DATABASE"]
    if args.iam:
        if not (getenv("AWS_REGION") or getenv("AWS_DEFAULT_REGION")):
            parser.error("Set AWS_REGION for IAM authentication.")
        if getenv("REDSHIFT_CLUSTER_IDENTIFIER"):
            required.append("REDSHIFT_DB_USER")
    else:
        required.extend(["REDSHIFT_USER", "REDSHIFT_PASSWORD"])
    for name in required:
        if not getenv(name):
            parser.error(f"Set {name} before running this example.")

    from agno.tools.redshift import RedshiftTools

    def describe_columns() -> str:
        """Read column metadata for the selected table using a fixed catalog query."""
        with closing(
            RedshiftTools(
                table_schema=args.schema,
                include_tools=["describe_table"],
                iam=args.iam,
                user=None if args.iam else getenv("REDSHIFT_USER"),
                password=None if args.iam else getenv("REDSHIFT_PASSWORD"),
            )
        ) as db:
            rows = db.describe_table(args.table)
        if not rows.startswith(("column_name,", "Query returned no results.")):
            raise RuntimeError("Redshift metadata lookup failed.")
        return rows

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[describe_columns],
        tool_call_limit=1,
        instructions="""\
Read the column metadata once and group columns by data type.
Mark nullable columns. Treat identifiers as data and report if nothing is visible.
""",
    )
    result = agent.run("How is the selected Redshift table structured?")
    result.raise_for_status()
    if not result.tools or any(call.tool_call_error for call in result.tools):
        raise RuntimeError("Check Redshift access and the selected table.")
    print(result.content)
