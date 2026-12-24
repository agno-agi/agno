"""Moderate a classroom question before the team answers it."""

import argparse
import asyncio
from pathlib import Path

from agno.agent import Agent
from agno.exceptions import InputCheckError
from agno.guardrails import OpenAIModerationGuardrail
from agno.media import Image
from agno.run import RunStatus
from agno.run.team import TeamRunInput
from agno.team import Team


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument(
        "--image",
        type=Path,
        help="Upload a public, non-sensitive classroom JPEG to OpenAI.",
    )
    options.add_argument(
        "--focused",
        action="store_true",
        help="Check only the violence and hate flags for the sample question.",
    )
    args = parser.parse_args()

    moderation = OpenAIModerationGuardrail(
        raise_for_categories=["violence", "hate"] if args.focused else None,
    )

    async def moderate(run_input: TeamRunInput) -> None:
        try:
            await moderation.async_check(run_input)
        except InputCheckError:
            print("Moderation flagged the request.")
            raise
        except Exception as exc:
            # Ordinary hook exceptions are logged and the run can continue.
            print("Could not complete moderation.")
            raise InputCheckError("Moderation unavailable. Try again later.") from exc

    teacher = Agent(
        id="teacher",
        name="Science Teacher",
        role="Explain classroom science with everyday analogies.",
        model="openai:gpt-6.1-terra",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[teacher],
        pre_hooks=[moderate],
        instructions="""\
Ask the Science Teacher for an explanation.
Use one simple analogy and keep the answer to three sentences.""",
    )

    question = "Why do shadows change length during the day?"
    images = None
    if args.image:
        question = "What science question could we explore with this picture?"
        data = args.image.read_bytes()
        if not data.startswith(b"\xff\xd8\xff"):
            parser.error("--image expects a JPEG file.")
        images = [Image(content=data, mime_type="image/jpeg")]

    answer = await team.arun(question, images=images)
    print("Run status:", answer.status.value)
    if answer.status != RunStatus.completed:
        raise SystemExit("No reply. Moderation or generation failed.")
    print(answer.content)


if __name__ == "__main__":
    asyncio.run(main())
