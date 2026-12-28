#!/usr/bin/env python3
"""Draft a conventional commit subject or check a message without changing Git."""

import json
import re
import sys
from argparse import ArgumentParser
from typing import Optional

COMMIT_TYPES = {
    "feat": "A new feature",
    "fix": "A bug fix",
    "docs": "Documentation changes",
    "style": "Formatting",
    "refactor": "Code restructuring",
    "perf": "Performance improvement",
    "test": "Adding or updating tests",
    "chore": "Maintenance tasks",
    "build": "Build system changes",
    "ci": "CI/CD changes",
    "revert": "Reverting a previous commit",
}


def validate(message: str) -> dict:
    """Check the subject line, including an optional scope and breaking-change marker."""
    subject = message.partition("\n")[0].rstrip()
    errors = []
    warnings = []
    match = re.fullmatch(r"([a-z]+)(?:\([^()\s]+\))?!?: (\S.*)", subject)
    if not match:
        errors.append("Expected 'type: description' or 'type(scope): description'")
    elif match[1] not in COMMIT_TYPES:
        errors.append(
            f"Unknown type '{match[1]}'. Choose from {', '.join(COMMIT_TYPES)}"
        )
    if len(subject) > 72:
        warnings.append(f"Subject is {len(subject)} characters. Aim for 72 or fewer.")
    return {"valid": not errors, "errors": errors, "warnings": warnings}


def generate(commit_type: str, description: str, scope: Optional[str] = None) -> dict:
    """Draft a single subject line from a type, a description and an optional scope."""
    prefix = f"{commit_type}({scope})" if scope else commit_type
    message = f"{prefix}: {description.strip()}"
    if len(message.splitlines()) != 1:
        return {"error": "Use a single line for the subject."}
    result = validate(message)
    if not result["valid"]:
        return {"error": result["errors"][0]}
    return {"message": message, "type": commit_type, "description": description.strip()}


def list_types() -> dict:
    """List the commit types accepted by this helper."""
    return {"types": COMMIT_TYPES}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "validate", help="Check the subject of a commit message"
    )
    check.add_argument("message", nargs="?", help="Commit message, or read from stdin")
    draft = commands.add_parser("generate", help="Draft a commit subject")
    draft.add_argument("type", choices=COMMIT_TYPES)
    draft.add_argument("description")
    draft.add_argument("scope", nargs="?")
    commands.add_parser("types", help="List available commit types")

    args = parser.parse_args()
    if args.command == "validate":
        result = validate(
            args.message if args.message is not None else sys.stdin.read()
        )
    elif args.command == "generate":
        result = generate(args.type, args.description, args.scope)
    else:
        result = list_types()
    print(json.dumps(result, indent=2))
