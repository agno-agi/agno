"""Inspect the full coding toolkit and search a small project locally."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.tools.coding import CodingTools

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        project = Path(folder)
        (project / "calendar_view.py").write_text(
            "from datetime import date\n\ntoday = date.today()\n",
            encoding="utf-8",
        )
        (project / "README.md").write_text("Calendar demo\n", encoding="utf-8")

        # all=True includes shell access. Keep this toolkit local to the script.
        tools = CodingTools(base_dir=project, all=True)
        print("Available tools", ", ".join(sorted(tools.functions)))
        print("Python files")
        print(tools.find(pattern="*.py"))
        print("Imports")
        print(tools.grep(pattern="^from ", include="*.py"))
