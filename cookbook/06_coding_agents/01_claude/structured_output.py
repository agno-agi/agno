"""Summarize the sample project's Python files as a typed Claude response.

Try --stream to inspect the final object after streaming or --count for a
one-run JSON Schema override. Each invocation submits one review.
"""

import argparse
from pathlib import Path

from agno.agents.claude import ClaudeAgent
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from pydantic import BaseModel


class FileSummary(BaseModel):
    path: str
    purpose: str


class ProjectSummary(BaseModel):
    language: str
    files: list[FileSummary]


def show_summary(result: RunOutput) -> None:
    if result.status != RunStatus.completed or not isinstance(
        result.content, ProjectSummary
    ):
        raise SystemExit("Claude did not return a validated project summary.")
    print(result.content.model_dump_json(indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stream", action="store_true", help="Show text as it arrives.")
    mode.add_argument(
        "--count", action="store_true", help="Count Python files instead."
    )
    args = parser.parse_args()

    agent = ClaudeAgent(
        name="Claude Project Summarizer",
        model="claude-sonnet-5-5",
        cwd=Path(__file__).resolve().parents[1] / "data" / "sample_project",
        tools=["Read", "Glob"],
        allowed_tools=["Read", "Glob"],
        permission_mode="dontAsk",
        setting_sources=[],
        strict_mcp_config=True,
        output_schema=ProjectSummary,
    )
    prompt = "Summarize each Python file in this directory. Use relative paths."

    if args.count:
        result = agent.run(
            "How many .py files are directly inside this directory?",
            output_schema={
                "type": "object",
                "properties": {"python_files": {"type": "integer"}},
                "required": ["python_files"],
                "additionalProperties": False,
            },
        )
        if (
            result.status != RunStatus.completed
            or not isinstance(result.content, dict)
            or type(result.content.get("python_files")) is not int
        ):
            raise SystemExit("Claude did not return an integer file count.")
        print("Python files:", result.content["python_files"])
    elif args.stream:
        # Streamed prose is provisional. Only use the parsed final answer as data.
        show_summary(agent.print_response(prompt, stream=True))
    else:
        show_summary(agent.run(prompt))
