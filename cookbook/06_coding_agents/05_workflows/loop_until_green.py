"""Let Claude correct a failing shipping test in a temporary project."""

import shutil
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.workflow import Loop, Step, StepOutput, Workflow


def tests_pass(outputs: list[StepOutput]) -> bool:
    """Stop when the engineer reports a successful test run."""
    return any(
        str(output.content).strip().split("\n")[-1] == "ALL TESTS PASS"
        for output in outputs
    )


def run(workspace: Path, db: SqliteDb) -> None:
    shutil.copytree(
        Path(__file__).resolve().parents[1] / "data" / "sample_project", workspace
    )
    # Free shipping starts at 100. The new test expects it too early.
    (workspace / "test_threshold.py").write_text(
        "from shipping import shipping_fee\n\n\n"
        "def test_free_shipping_starts_at_the_threshold():\n"
        "    assert shipping_fee(50) == 0\n"
    )

    engineer = ClaudeAgent(
        id="claude-engineer",
        name="Claude Engineer",
        model="claude-sonnet-5-5",
        cwd=str(workspace),
        tools=["Read", "Edit", "Bash"],
        allowed_tools=["Read", "Edit", "Bash(pytest -q)"],
        permission_mode="dontAsk",
        setting_sources=[],
        strict_mcp_config=True,
        db=db,
    )
    workflow = Workflow(
        id="loop-until-green",
        name="Loop Until Green",
        steps=[
            Loop(
                name="fix-tests",
                steps=[Step(name="engineer", agent=engineer)],
                end_condition=tests_pass,
                max_iterations=3,
            )
        ],
        db=db,
    )
    workflow.print_response(
        """\
Run pytest -q. Compare test_threshold.py with the shipping policy in shipping.py.
Correct only the test if it expects the wrong threshold. Run pytest -q again.
Only after the tests pass, write ALL TESTS PASS on its own final line.
""",
        session_id="loop-until-green",
        stream=True,
    )
    print("Final test")
    print((workspace / "test_threshold.py").read_text())


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/workflow.db")) as db,
    ):
        run(Path(folder) / "project", db)
