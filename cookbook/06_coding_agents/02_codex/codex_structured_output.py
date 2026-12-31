"""Stream a movie pitch, then inspect the parsed final answer.

Use --title to override the default Pydantic model with a JSON Schema for
one turn. Each invocation makes one request to Codex.
"""

import argparse
import os
from tempfile import TemporaryDirectory

from agno.agents.codex import CodexAgent
from pydantic import BaseModel, Field


class Movie(BaseModel):
    title: str
    year: int
    genres: list[str]
    one_line_pitch: str = Field(description="A single sentence selling the movie")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--title", action="store_true", help="Return only a documentary title."
    )
    args = parser.parse_args()

    with TemporaryDirectory() as workspace:
        agent = CodexAgent(
            name="Codex Movie Writer",
            model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
            cwd=workspace,
            sandbox_mode="read-only",
            approval_mode="deny_all",
            output_schema=Movie,
        )

        # Commentary can arrive before the answer. Read the printer's final result.
        if args.title:
            result = agent.print_response(
                "Suggest a title for a documentary about bees. Do not use tools.",
                output_schema={
                    "type": "object",
                    "properties": {"title": {"type": "string"}},
                    "required": ["title"],
                    "additionalProperties": False,
                },
                stream=True,
            )
            if not isinstance(result.content, dict) or not isinstance(
                result.content.get("title"), str
            ):
                raise SystemExit("Codex did not return a title.")
            print("Documentary title:", result.content["title"])
        else:
            result = agent.print_response(
                "Invent a science fiction movie set on Mars. Do not use tools.",
                stream=True,
            )
            if not isinstance(result.content, Movie):
                raise SystemExit("Codex did not return a validated Movie.")
            print("Genres:", ", ".join(result.content.genres))
