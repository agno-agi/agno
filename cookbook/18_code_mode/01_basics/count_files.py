"""Use a %%bash cell to count Python files in the Code Mode examples."""

from pathlib import Path

from agno.agent import Agent
from agno.tools.code import CodeMode

if __name__ == "__main__":
    # The working directory sets where commands start. It does not restrict access.
    code = CodeMode(cwd=str(Path(__file__).resolve().parents[1]))

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[code],
        instructions="""\
Use a single %%bash cell to inspect the current directory and its subdirectories.
Use read-only commands and report just the file count and Python version.
""",
    )

    try:
        agent.print_response(
            "How many .py files are in this directory tree? What does python3 --version report?",
            session_id="code-mode-shell",
            stream=True,
        )
    finally:
        code.shutdown()
