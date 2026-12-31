"""Show how a single Morph edit changes a temporary Python file."""

import argparse
import os
from difflib import unified_diff
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.tools import tool

original = """\
def total(values):
    result = 0
    for value in values:
        result += value
    return result
"""

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Send the sample to OpenAI and Morph. Charges may apply.",
    )
    if not parser.parse_args().apply:
        print(original)
        parser.print_help()
        raise SystemExit

    if not os.getenv("OPENAI_API_KEY") or not os.getenv("MORPH_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY and MORPH_API_KEY to apply the edit.")

    from agno.tools.models.morph import MorphTools

    editor = MorphTools(model="morph-v3-large")
    with TemporaryDirectory() as folder:
        target = Path(folder) / "totals.py"
        target.write_text(original, encoding="utf-8")

        # Only the host chooses the file. The agent supplies the edit.
        @tool(stop_after_tool_call=True)
        def edit_sample(instructions: str, code_edit: str) -> str:
            """Apply one update to the sample function using Morph Fast Apply."""
            return editor.edit_file(str(target), instructions, code_edit)

        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[edit_sample],
            tool_choice="required",
            tool_call_limit=1,
            instructions="""\
Use edit_sample once. Describe the change and provide the updated function.
Keep the function name and preserve its behavior for integer lists.""",
        )
        answer = agent.run(
            f"Add type hints and a docstring, then replace the loop with sum.\n{original}"
        )
        answer.raise_for_status()
        updated = target.read_text(encoding="utf-8")
        if not updated.strip() or updated == original:
            raise SystemExit(
                "Morph returned no change. Check the tool result and credentials."
            )

        # Review the diff without executing the returned code.
        print(
            "\n".join(
                unified_diff(
                    original.splitlines(),
                    updated.splitlines(),
                    fromfile="before",
                    tofile="after",
                    lineterm="",
                )
            )
        )
