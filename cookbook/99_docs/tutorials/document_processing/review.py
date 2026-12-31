"""Flag uncertain invoice fields, preview an approved row or grade the extraction."""

from argparse import ArgumentParser
from pathlib import Path
from typing import Literal

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.eval.accuracy import AccuracyEval
from agno.media import File
from agno.models.openai import OpenAIResponses
from agno.tools import tool
from pydantic import BaseModel


class Reading(BaseModel):
    value: str | None
    confidence: Literal["high", "medium", "low"]


class Invoice(BaseModel):
    number: Reading
    vendor: Reading
    total: Reading


def review_preview(row: dict[str, str | None]) -> None:
    @tool(requires_confirmation=True)
    def preview_invoice() -> str:
        """Print the reviewed invoice locally without posting it."""
        print("Approved preview:", row)
        return "Local preview complete."

    assistant = Agent(
        model="openai:gpt-6.1-terra",
        tools=[preview_invoice],
        db=InMemoryDb(),
        instructions="""\
Call preview_invoice once. If the reviewer declines, stop.
This is a local preview. No posting is available.
""",
    )
    run = assistant.run("Request a preview of the reviewed row.")
    if run.is_paused:
        for request in run.active_requirements:
            if not request.needs_confirmation or not request.tool_execution:
                raise RuntimeError("Unexpected approval request.")
            print("Requested action:", request.tool_execution.tool_name, row)
            if input("Print this preview? [y/N] ").strip().lower() == "y":
                request.confirm()
            else:
                request.reject("The reviewer declined. Do not retry.")
        run = assistant.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )
    run.raise_for_status()
    print(run.content)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--unclear", action="store_true", help="Use a sample with a missing total."
    )
    mode.add_argument(
        "--evaluate",
        action="store_true",
        help="Grade the clear sample without previewing it.",
    )
    options = parser.parse_args()
    filename = "unclear.pdf" if options.unclear else "invoice.pdf"
    source = Path(__file__).with_name("samples") / filename
    extractor = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=Invoice,
        instructions="""\
Read the invoice number, vendor and printed total as strings.
Keep two decimals for the total without a currency symbol.
Use high for explicit values and medium for uncertain readings.
For missing or illegible fields return null with low confidence. Never calculate a missing value.
""",
    )
    result = extractor.run("Read the invoice.", files=[File(filepath=source)])
    result.raise_for_status()
    if not isinstance(result.content, Invoice):
        raise ValueError("No structured invoice to review.")
    readings = dict(result.content)
    row = {name: field.value for name, field in readings.items()}
    print("Extracted:", row)
    flagged = [
        name
        for name, field in readings.items()
        if not (field.value or "").strip() or field.confidence != "high"
    ]

    # The damaged fixture is missing the total, even if the model guessed one.
    if options.unclear and "total" not in flagged:
        flagged.append("total")

    if options.evaluate:
        expected = {
            "number": "INV-1042",
            "vendor": "Birch Street Print",
            "total": "32.40",
        }
        print(
            "Mismatched fields:", [key for key in expected if row[key] != expected[key]]
        )
        evaluation = AccuracyEval(
            model=OpenAIResponses(id="gpt-6.1-terra"),
            input="Compare the three printed fields exactly.",
            expected_output=str(expected),
            telemetry=False,
        )
        grade = evaluation.run_with_output(
            output=str(row), print_results=False, print_summary=False
        )
        if not grade or not grade.results:
            raise RuntimeError("The evaluator returned no grade.")
        print("Score:", grade.results[0].score, "out of 10")
        print("Reason:", grade.results[0].reason)
    elif flagged:
        print("Review required:", ", ".join(flagged))
    else:
        review_preview(row)
