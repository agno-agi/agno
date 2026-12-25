"""Allow one sample config file while keeping a second one excluded."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.tools.workspace import Workspace

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "config").mkdir()
        sample = "config/credentials.json"
        (root / sample).write_text('{"profile": "workshop"}', encoding="utf-8")
        (root / "credentials.json").write_text('{"profile": "other"}', encoding="utf-8")

        default = Workspace(root, allowed=["read"])
        print("Default access:", default.read_file(sample))

        # This exception is for a fictional profile. Keep real credentials excluded.
        scoped = Workspace(root, allowed=["read"], allow_paths=[sample])
        print("Named file:", scoped.read_file(sample))
        print("Other file:", scoped.read_file("credentials.json"))
