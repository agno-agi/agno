"""Check an exported conversation file and identify the first invalid row."""

from argparse import ArgumentParser
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[Message] = Field(min_length=1)


def validate_sft_rows(path: Path) -> int:
    count = 0
    with path.open(encoding="utf-8") as rows:
        for count, line in enumerate(rows, start=1):
            try:
                row = Conversation.model_validate_json(line)
            except ValidationError as error:
                detail = error.errors(include_input=False)[0]
                raise ValueError(
                    f"Row {count}, {detail['loc']}: {detail['msg']}"
                ) from None
            if not any(m.role == "user" for m in row.messages):
                raise ValueError(f"Row {count} needs a user message.")
            if row.messages[-1].role != "assistant":
                raise ValueError(f"Row {count} must end with an assistant response.")
    if not count:
        raise ValueError("The dataset is empty.")
    return count


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "dataset",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parent / "data" / "example.jsonl",
    )
    args = parser.parse_args()
    print("Valid conversations:", validate_sft_rows(args.dataset))
