"""Give Codex a workflow diagram and a CSV in one turn.

Codex receives a native image and a local file path for the CSV.
"""

import os
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.media import File, Image
from agno.run.base import RunStatus

DIAGRAM = Path(__file__).resolve().parents[2] / "04_workflows/assets/step_io_flow.png"


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = Path(folder) / "workspace"
        workspace.mkdir()
        agent = CodexAgent(
            id="media-demo",
            model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
            sandbox_mode="read-only",
            approval_mode="deny_all",
            db=db,
            cwd=str(workspace),
        )
        diagram = Image(
            content=DIAGRAM.read_bytes(), format="png", mime_type="image/png"
        )
        timings = File(
            content=b"phase,milliseconds\ninput,30\nexecution,120\noutput,50\n",
            filename="timings.csv",
            mime_type="text/csv",
        )

        run = agent.run(
            """\
Name the middle box in the attached workflow diagram.
Read timings.csv and report the total time in milliseconds.
""",
            images=[diagram],
            files=[timings],
            session_id="media",
        )
        if run.status != RunStatus.completed:
            raise SystemExit(f"Attachment review ended with {run.status.value}.")
        print("Answer:", run.content)
        if run.input:
            print("Recorded images:", len(run.input.images or []))
            print("Recorded files:", [file.filename for file in run.input.files or []])
        print("Staged files removed:", not (workspace / ".agno/uploads").exists())
