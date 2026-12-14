"""Let an agent report a company-wide Finding or one about a Goal.

Set OPENAI_API_KEY and run this file. The Goal and its Source live in a
temporary directory. No Routine or scheduler is needed.
"""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.company.manager import CompanyManager
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.openai import OpenAIResponses
from agno.tools.company import CompanyTools


def check_company(directory: Path, model: Model) -> None:
    db = SqliteDb(db_file=str(directory / "observations.db"))
    researcher = Agent(
        id="researcher",
        model=model,
        tools=[
            CompanyTools(db, include_tools=["list_goal_findings", "report_finding"])
        ],
    )
    researcher.run(
        "In my interviews this week, three customers independently asked for CSV exports. "
        "Record this as a company-wide Finding based on my interview summary. "
        "There is no Goal or Source. Leave goal_id and evidence_links null."
    )
    (saved,), _ = db.get_findings(company_only=True)
    assert saved["goal_id"] is None and saved["agent_id"] == researcher.id
    print(saved["finding"])
    db.close()


def check_pilot(directory: Path, model: Model) -> None:
    notes = directory / "notes.md"
    notes.write_text(
        "Acme is waiting for production credentials before testing. "
        "Engineering confirmed that Acme can test in the sandbox today."
    )
    db = SqliteDb(db_file=str(directory / "company.db"))
    company = CompanyManager(db)
    company.create(id="pilots", name="Get customer pilots moving")
    company.create_source(
        goal_id="pilots", source_id="notes", type="markdown", reference=str(notes)
    )
    researcher = Agent(
        id="researcher",
        model=model,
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
    )
    result = researcher.run(
        "Check existing Findings on Goal pilots. Read notes.md from Source notes. "
        "Report how Acme can start testing sooner as a Finding on Goal pilots. "
        "Cite the link returned by read_goal_source."
    )
    (saved,), _ = db.get_findings(goal_id="pilots")
    assert saved["agent_id"] == researcher.id and saved["run_id"] == result.run_id
    assert saved["routine_id"] is None and saved["schedule_run_id"] is None
    print(saved["title"])
    print(saved["finding"])

    researcher.run("Acknowledge all Findings on Goal pilots.", user_id="sam")
    (reviewed,), _ = db.get_findings(goal_id="pilots")
    assert reviewed["acknowledged_by"] == "sam"
    print("Sam acknowledged the Finding. It remains in the Goal history.")
    db.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        model = OpenAIResponses(id="gpt-5.6-luna")
        check_company(Path(tmp), model)
        check_pilot(Path(tmp), model)
