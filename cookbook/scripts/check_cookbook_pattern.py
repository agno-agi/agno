#!/usr/bin/env python3
"""Check cookbook examples for docstrings, main guards and work done on import."""

from __future__ import annotations

import argparse
import ast
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF]")
SKIP_FILE_NAMES = {"__init__.py", "__main__.py"}
SKIP_DIR_NAMES = {"__pycache__", ".git", ".context"}


@dataclass
class Violation:
    path: str
    line: int
    code: str
    message: str


def iter_python_files(base_dir: Path, recursive: bool) -> list[Path]:
    pattern = "**/*.py" if recursive else "*.py"
    files: list[Path] = []
    for path in sorted(base_dir.glob(pattern)):
        if not path.is_file():
            continue
        if path.name in SKIP_FILE_NAMES:
            continue
        if any(part in SKIP_DIR_NAMES for part in path.parts):
            continue
        files.append(path)
    return files


def is_main_guard(node: ast.stmt) -> bool:
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
        return False
    test = node.test
    if len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq):
        return False
    left, right = test.left, test.comparators[0]
    if isinstance(left, ast.Constant):
        left, right = right, left
    return (
        isinstance(left, ast.Name)
        and left.id == "__name__"
        and isinstance(right, ast.Constant)
        and right.value == "__main__"
    )


def _data_operation(func: ast.Attribute, keywords: list[ast.keyword]) -> bool:
    """Recognize common file, HTTP and ingestion calls without importing SDKs."""
    if func.attr in {"write_text", "write_bytes", "upload_to_file_search_store"}:
        return True
    if func.attr in {
        "insert_many",
        "ainsert_many",
        "download_knowledge_filters_sample_data",
    }:
        return True
    if func.attr in {"insert", "ainsert"}:
        # list.insert() does not take a knowledge source.
        return any(
            kw.arg in {"url", "path", "text_content", "remote_content"}
            for kw in keywords
        )
    if func.attr in {
        "clear_memories",
        "clear_user_memories",
        "aclear_user_memories",
        "delete_user_memory",
        "delete_user_memories",
        "delete_session",
        "delete_sessions",
        "adelete_session",
    }:
        return True
    owner = func.value
    if func.attr == "clear":
        # Avoid flagging list.clear() and other local collection operations.
        if isinstance(owner, ast.Name):
            return owner.id in {"memory_manager", "db"}
        if isinstance(owner, ast.Attribute):
            return owner.attr in {"memory_manager", "db"}
    if func.attr in {"unlink", "rmdir"}:
        return True
    if isinstance(owner, ast.Name):
        if owner.id == "os" and func.attr in {"remove", "removedirs"}:
            return True
        if owner.id == "shutil" and func.attr == "rmtree":
            return True
    if isinstance(owner, ast.Name) and owner.id in {"requests", "httpx"}:
        return func.attr in {"get", "post", "put", "patch", "delete", "request"}
    if isinstance(owner, ast.Attribute):
        if owner.attr == "files":
            return func.attr in {"get", "upload", "delete", "create"}
        if owner.attr in {"caches", "file_search_stores"}:
            return func.attr in {"create", "delete"}
    return False


class ImportCalls(ast.NodeVisitor):
    """Find direct calls that run a demo or access external data during import."""

    def __init__(self) -> None:
        self.calls: list[ast.Call] = []

    def visit_If(self, node: ast.If) -> None:
        if is_main_guard(node):
            for statement in node.orelse:
                self.visit(statement)
        else:
            self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        # Decorators and default arguments execute when the function is defined.
        for decorator in node.decorator_list:
            self.visit(decorator)
        self.visit(node.args)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self.visit(node.args)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if (
            isinstance(func, ast.Name)
            and func.id == "download_knowledge_filters_sample_data"
        ):
            self.calls.append(node)
        if isinstance(func, ast.Attribute):
            # Avoid flagging unrelated calls such as subprocess.run().
            model_run = (
                func.attr in {"run", "arun"}
                and isinstance(func.value, ast.Name)
                and func.value.id.split("_")[-1] in {"agent", "team", "workflow"}
            )
            demo_call = func.attr in {
                "print_response",
                "aprint_response",
                "serve",
                "drop",
                "drop_table",
            }
            if demo_call or model_run or _data_operation(func, node.keywords):
                self.calls.append(node)
        self.generic_visit(node)


def in_process_clients(tree: ast.Module) -> list[ast.Call]:
    """Find in-process HTTP clients, even inside a main guard or helper."""
    names = {"TestClient", "ASGITransport"}
    aliases = {
        alias.asname
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if alias.name in names and alias.asname
    }
    constructors = names | aliases
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id in constructors)
            or (isinstance(node.func, ast.Attribute) and node.func.attr in names)
        )
    ]


def validate_file(path: Path) -> list[Violation]:
    violations: list[Violation] = []
    text = path.read_text(encoding="utf-8")

    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        violations.append(
            Violation(
                path=path.as_posix(),
                line=exc.lineno or 1,
                code="syntax_error",
                message=exc.msg,
            )
        )
        return violations

    if not ast.get_docstring(tree, clean=False):
        violations.append(
            Violation(
                path=path.as_posix(),
                line=1,
                code="missing_docstring",
                message="Module docstring is required.",
            )
        )

    guards = [
        stmt for stmt in tree.body if isinstance(stmt, ast.If) and is_main_guard(stmt)
    ]
    if not path.name.startswith("_") and not guards:
        violations.append(
            Violation(
                path=path.as_posix(),
                line=1,
                code="missing_main_gate",
                message='Missing `if __name__ == "__main__":` execution gate.',
            )
        )

    for guard in guards:
        if all(
            isinstance(stmt, ast.Pass)
            or (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant))
            for stmt in guard.body
        ):
            violations.append(
                Violation(
                    path=path.as_posix(),
                    line=guard.lineno,
                    code="empty_main_gate",
                    message="Put the runnable example inside the main guard.",
                )
            )

    for call in in_process_clients(tree):
        violations.append(
            Violation(
                path=path.as_posix(),
                line=call.lineno,
                code="in_process_client",
                message="Move the test client to libs/agno/tests and show how to run the server in the cookbook.",
            )
        )

    visitor = ImportCalls()
    visitor.visit(tree)
    for call in visitor.calls:
        violations.append(
            Violation(
                path=path.as_posix(),
                line=call.lineno,
                code="call_on_import",
                message=f"Move {ast.unparse(call.func)}() behind the main guard.",
            )
        )

    for match in EMOJI_RE.finditer(text):
        line = text[: match.start()].count("\n") + 1
        violations.append(
            Violation(
                path=path.as_posix(),
                line=line,
                code="emoji_not_allowed",
                message="Emoji characters are not allowed in cookbook Python files.",
            )
        )

    return violations


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-dir",
        default="cookbook/00_quickstart",
        help="Base directory containing cookbook python examples.",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="Scan python files recursively under base-dir.",
    )
    parser.add_argument(
        "--output-format",
        choices=["text", "json"],
        default="text",
        help="Output format (default: text).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    base_dir = Path(args.base_dir).resolve()
    files = iter_python_files(base_dir=base_dir, recursive=args.recursive)

    violations: list[Violation] = []
    for path in files:
        violations.extend(validate_file(path))

    payload = {
        "base_dir": base_dir.as_posix(),
        "checked_files": len(files),
        "violation_count": len(violations),
        "violations": [asdict(v) for v in violations],
    }

    if args.output_format == "json":
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"Checked {payload['checked_files']} file(s) in {payload['base_dir']}. "
            f"Violations: {payload['violation_count']}"
        )
        for v in violations:
            print(f"{v.path}:{v.line} [{v.code}] {v.message}")

    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
