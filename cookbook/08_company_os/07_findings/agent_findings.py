"""Record an interview insight and a separate Finding about a customer pilot."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb
from agno.tools.company import CompanyTools


def review(db: SqliteDb) -> None:
    company = CompanyManager(db)
    company.create(id="pilots", name="Help customers start testing")
    company.create_source(
        goal_id="pilots",
        source_id="engineering",
        type="markdown",
        reference=str(Path(__file__).with_name("engineering.md").resolve()),
    )

    researcher = Agent(
        id="researcher",
        model="openai:gpt-6.1-terra",
        tools=[
            CompanyTools(
                db,
                include_tools=[
                    "read_goal_source",
                    "list_goal_findings",
                    "report_finding",
                    "acknowledge_goal_findings",
                ],
            )
        ],
        instructions="""\
Check existing Findings before reporting a discovery.
Cite the link from read_goal_source for a Finding on a Goal.
For an interview without a Source, explain the basis in the Finding.
Only acknowledge Findings when asked.
""",
    )

    researcher.print_response(
        "Three customers asked for CSV exports in this week's interviews. "
        "Record this company-wide, without a Goal or evidence links."
    )
    researcher.print_response(
        "Northstar is waiting for production credentials. Read engineering.md "
        "from Source engineering and report how testing could start sooner "
        "as a Finding on Goal pilots."
    )
    researcher.print_response("Acknowledge all Findings on Goal pilots.", user_id="sam")

    for finding in db.get_findings()[0]:
        scope = finding["goal_id"] or "company"
        reviewer = finding["acknowledged_by"] or "awaiting review"
        print(f"{scope} | {finding['title']} | {reviewer}")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=str(Path(directory) / "findings.db"))
        try:
            review(db)
        finally:
            db.close()
