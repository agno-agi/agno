"""Restore a workspace and conversation while leaving credentials behind."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.sandbox.checkpoint import (
    CheckpointArchive,
    CheckpointRef,
    FileCheckpointStore,
)


def save_checkpoint(root: Path, objects: Path) -> CheckpointRef:
    workspace = root / "workspace"
    native = root / "native"
    workspace.mkdir()
    native.mkdir()
    (workspace / ".gitignore").write_text("ignored.txt\n")
    (workspace / "ignored.txt").write_text("preserve me")
    (native / "transcript.jsonl").write_text('{"message":"remember this"}\n')
    (native / "auth.json").write_text("placeholder")

    archive = root / "checkpoint.tar"
    CheckpointArchive().capture(
        {"workspace": workspace, "native": native},
        archive,
        state={
            "run_id": "example",
            "native_id": "native-example",
            "conversation": ["remember this"],
        },
        exclude=["native/auth.json"],
    )
    return FileCheckpointStore(objects).put(archive)


def main() -> None:
    with TemporaryDirectory() as folder:
        objects = Path(folder) / "objects"
        with TemporaryDirectory() as original:
            reference = save_checkpoint(Path(original), objects)

        # The original workspace is gone. Open the same store from a new instance.
        replacement = Path(folder) / "replacement"
        state = FileCheckpointStore(objects).restore(reference, replacement)
        if (replacement / "native/auth.json").exists():
            raise RuntimeError("The credential placeholder should have been excluded.")
        print("Restored conversation", state["conversation"])
        print(
            "Restored transcript",
            (replacement / "native/transcript.jsonl").read_text().strip(),
        )
        print(
            "Restored ignored file", (replacement / "workspace/ignored.txt").read_text()
        )
        print("The credential placeholder was excluded.")


if __name__ == "__main__":
    main()
