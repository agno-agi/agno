"""Review a coding agent's edits on a fresh two-file Python project."""

import argparse
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.tools.coding import CodingTools

SOURCE = """def factorial(n: int) -> int:
    return 1 if n <= 1 else n * factorial(n - 1)
"""

TEST = """import unittest

from math_utils import factorial


class TestFactorial(unittest.TestCase):
    def test_factorial(self):
        self.assertEqual(factorial(5), 120)
"""

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--review",
        action="store_true",
        help="Offer to run the tests after you inspect both files.",
    )
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        project = Path(folder)
        source = project / "math_utils.py"
        test = project / "test_math_utils.py"
        source.write_text(SOURCE, encoding="utf-8")
        test.write_text(TEST, encoding="utf-8")

        agent = Agent(
            name="Coding Agent",
            model="openai:gpt-6.1-terra",
            tools=[
                CodingTools(
                    base_dir=project,
                    restrict_to_base_dir=True,
                    enable_write_file=False,
                    enable_run_shell=False,
                )
            ],
            instructions="""\
Read math_utils.py and test_math_utils.py before editing.
Keep the existing positive test and add a regression test.
Make the changes in the two files. The user runs the tests separately.""",
        )
        answer = agent.run("Make factorial raise ValueError on negative inputs.")
        answer.raise_for_status()

        for path in (source, test):
            print(f"\n{path.name}")
            for line in path.read_text(encoding="utf-8").splitlines():
                print(line.encode("unicode_escape").decode("ascii"))

        if (
            source.read_text(encoding="utf-8") == SOURCE
            or test.read_text(encoding="utf-8") == TEST
        ):
            raise SystemExit("Expected edits to both files. Tests skipped.")
        if args.review and sys.stdin.isatty():
            print("These files will run with your account's permissions.")
            if input("Type RUN to execute the reviewed tests: ") == "RUN":
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-S",
                        "-B",
                        "-m",
                        "unittest",
                        "discover",
                        "-v",
                    ],
                    cwd=project,
                    env={},
                    check=True,
                    timeout=15,
                )
        else:
            print(
                "Preview only. Use --review in a terminal to review a new run and test it."
            )
