"""Read one exported conversation at a time without starting a training job."""

import json
from argparse import ArgumentParser
from pathlib import Path


def load_message_rows(path: Path):
    with path.open(encoding="utf-8") as rows:
        for line in rows:
            yield json.loads(line)["messages"]


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "dataset",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parent / "data" / "example.jsonl",
    )
    args = parser.parse_args()
    for number, messages in enumerate(load_message_rows(args.dataset), start=1):
        print("Conversation", number)
        for message in messages:
            print(message["role"], message["content"])
