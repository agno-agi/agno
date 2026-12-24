"""Read a diagram and release notes, then reopen the notes in a new workspace.

Claude uses Read for both attachments. SQLite retains the inputs after
the temporary copies have been removed.
"""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.media import File, Image
from agno.run.base import RunStatus

DIAGRAM = Path(__file__).resolve().parents[2] / "04_workflows/assets/step_io_flow.png"


def make_agent(workspace: Path, db: SqliteDb) -> ClaudeAgent:
    workspace.mkdir()
    return ClaudeAgent(
        id="media-demo",
        model="claude-sonnet-5-5",
        db=db,
        cwd=workspace,
        tools=["Read"],
        allowed_tools=["Read"],
        permission_mode="dontAsk",
        setting_sources=[],
        strict_mcp_config=True,
    )


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = Path(folder) / "first"
        agent = make_agent(workspace, db)
        diagram = Image(
            content=DIAGRAM.read_bytes(), format="png", mime_type="image/png"
        )
        notes = File(
            content=b"Workflow release\nCodename: tangerine-walrus-88\nOwner: platform team\n",
            filename="release-notes.txt",
            mime_type="text/plain",
        )

        run = agent.run(
            """\
Use Read to open both attachments. Name the middle box in the workflow
diagram and give the release codename from the notes.
""",
            images=[diagram],
            files=[notes],
            session_id="media",
        )
        if run.status != RunStatus.completed:
            raise SystemExit(f"Attachment review ended with {run.status.value}.")
        print("Answer:", run.content)
        if run.input:
            print("Recorded images:", len(run.input.images or []))
            print("Recorded files:", [file.filename for file in run.input.files or []])
        print("Staged files removed:", not (workspace / ".agno/uploads").exists())

        # No new attachments. Agno restores the originals under this workspace.
        second = Path(folder) / "second"
        reviewer = make_agent(second, db)
        later = reviewer.run(
            "Use Read to reopen the release notes. Quote the owner line.",
            session_id="media",
        )
        if later.status != RunStatus.completed:
            raise SystemExit(f"The follow-up ended with {later.status.value}.")
        print("Answer in the second workspace:", later.content)
        print("Restored files removed:", not (second / ".agno/uploads").exists())
