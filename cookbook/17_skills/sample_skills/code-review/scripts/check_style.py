#!/usr/bin/env python3
"""Check Python source for naming and whitespace issues without running it."""

import ast
import json
import sys
from argparse import ArgumentParser
from typing import TypedDict


class Issue(TypedDict):
    line: int
    issue: str


def check_style(code: str) -> dict:
    """Report whitespace and naming issues with line numbers."""
    issues: list[Issue] = []
    for number, line in enumerate(code.splitlines(), 1):
        if len(line) > 100:
            issues.append(
                {"line": number, "issue": f"Line exceeds 100 characters ({len(line)})"}
            )
        if line.endswith((" ", "\t")):
            issues.append({"line": number, "issue": "Trailing whitespace"})

    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        issues.append({"line": error.lineno or 1, "issue": error.msg})
    else:
        seen = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Store):
                continue
            name = node.id
            if name in seen:
                continue
            seen.add(name)
            if name[0].islower() and not name.islower():
                issues.append(
                    {"line": node.lineno, "issue": f"Use snake_case for '{name}'"}
                )
            elif len(name) == 1 and name not in "ijkxyz_":
                issues.append(
                    {
                        "line": node.lineno,
                        "issue": f"Use a descriptive name for '{name}'",
                    }
                )

    issues.sort(key=lambda issue: issue["line"])
    return {"total_issues": len(issues), "issues": issues, "passed": not issues}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("code", nargs="?", help="Python source, or read from stdin")
    args = parser.parse_args()
    code = args.code if args.code is not None else sys.stdin.read()
    print(json.dumps(check_style(code), indent=2))
