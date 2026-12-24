"""Preview or run cookbook examples.

Preview a folder with --dry-run. Use --batch for reviewed local examples
and add --include-models to allow paid calls. Passing one Python file runs
it directly, even if it is outside the reviewed list. Review its effects first.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from fnmatch import fnmatch
from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table
from rich.text import Text

if __package__:
    from .check_cookbook_pattern import ImportCalls, in_process_clients, is_main_guard
else:
    from check_cookbook_pattern import ImportCalls, in_process_clients, is_main_guard

COOKBOOK = Path(__file__).resolve().parents[1]
BATCH_FILE = Path(__file__).with_name("batch.txt")
# Agno can log a failed run and still return normally to the example.
RUN_ERROR = re.compile(
    r"^[ \t]*ERROR[ \t]+(?:Error in (?:Agent|Team(?: task)?) run(?: \([^)]+\))?:"
    r"|Error creating eval run:|(?:API connection error|Model authentication error|Error) from OpenAI API:).*",
    re.MULTILINE,
)
# Enough tail to hold a traceback and the failing assertion, without pasting a
# whole rollout transcript into the report.
FAILURE_TAIL_LINES = 40

console = Console()
app = typer.Typer(add_completion=False)


@dataclass
class Result:
    script: str
    status: str  # PASS | FAIL | TIMEOUT
    returncode: int
    duration_seconds: float
    attempts: int = 1
    error: Optional[str] = None
    output_tail: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == "PASS"


def resolve_python(python_bin: Optional[str]) -> str:
    """Prefer the demo venv: cookbooks need model SDKs the dev venv may lack."""
    if python_bin:
        return python_bin
    demo = Path(".venvs/demo/bin/python")
    return demo.as_posix() if demo.exists() else sys.executable


def read_batch() -> dict[Path, tuple[str, str]]:
    entries = {}
    for number, line in enumerate(
        BATCH_FILE.read_text(encoding="utf-8").splitlines(), 1
    ):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = line.split(maxsplit=2)
        if len(fields) != 3 or fields[0] not in {"local", "model"}:
            raise ValueError(
                f"{BATCH_FILE}:{number}: expected local/model, path and description"
            )
        mode, name, note = fields
        path = Path(name)
        if (
            path.is_absolute()
            or ".." in path.parts
            or path.suffix != ".py"
            or path in entries
        ):
            raise ValueError(f"{BATCH_FILE}:{number}: invalid or duplicate path {name}")
        entries[path] = (mode, note)
    return entries


def _skip_reason(path: Path) -> Optional[str]:
    """Reject common mistakes even for a listed file. Review still matters."""
    if any(re.fullmatch(r"(?:\d+_)?_?archives?", part) for part in path.parts):
        return "archive"
    if any(part in {"scripts", "tests", "data", "__pycache__"} for part in path.parts):
        return "tooling, tests or data"
    if path.name.startswith("test_") or path.name.endswith("_test.py"):
        return "test"
    if re.match(r"^_(?!\d)", path.name) or path.name in {"helpers.py", "utils.py"}:
        return "support module"
    if path.name == "server.py" or path.name.endswith("_server.py"):
        return "server"
    return None


def _check_entry(script: Path, mode: str) -> Optional[str]:
    try:
        tree = ast.parse(script.read_bytes(), filename=str(script))
    except (OSError, SyntaxError, ValueError) as exc:
        return f"cannot parse script ({exc})"
    if not any(is_main_guard(stmt) for stmt in tree.body):
        return "missing main guard"
    visitor = ImportCalls()
    visitor.visit(tree)
    if visitor.calls:
        return "work at import time"
    if in_process_clients(tree):
        return "requires individual review (in-process test client)"
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name in {
            "input",
            "ask",
            "serve",
            "cli_app",
            "drop",
            "drop_table",
        }:
            return f"requires individual review ({name})"
        if mode == "local" and name in {
            "Agent",
            "Team",
            "Workflow",
            "print_response",
            "aprint_response",
            "run_rollouts",
        }:
            return f"possible model call ({name})"
    return None


@dataclass
class Selection:
    script: Path
    selected: bool
    reason: str


def discover(
    directory: Path, recursive: bool, pattern: Optional[str], include_models: bool
) -> list[Selection]:
    entries = read_batch()
    walker = directory.rglob("*.py") if recursive else directory.glob("*.py")
    plan = []
    for script in sorted(walker):
        if pattern is not None and not fnmatch(script.name, pattern):
            continue
        if script.is_symlink() or not script.is_file():
            plan.append(Selection(script, False, "not a regular file or is a symlink"))
            continue
        try:
            path = script.resolve().relative_to(COOKBOOK)
        except ValueError:
            plan.append(Selection(script, False, "outside cookbook"))
            continue
        reason = _skip_reason(path)
        if reason or path not in entries:
            plan.append(Selection(script, False, reason or "not in batch.txt"))
            continue
        mode, note = entries[path]
        reason = _check_entry(script, mode)
        if not reason and mode == "model" and not include_models:
            reason = f"needs --include-models ({note})"
        plan.append(Selection(script, reason is None, reason or f"{mode} - {note}"))
    return plan


def _as_text(value: object) -> str:
    """TimeoutExpired carries RAW BYTES even under text=True -- decoding only
    happens on the normal return path -- and stderr may be None. Both must be
    normalised before they are joined."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _first_exception_line(output: str) -> Optional[str]:
    """The exception line is what belongs in a summary row; the full tail stays
    in the report."""
    for line in reversed(output.splitlines()):
        stripped = line.strip()
        if stripped and (
            ("Error" in stripped and ":" in stripped) or stripped.startswith("assert")
        ):
            return stripped[:200]
    return None


def run_once(script: Path, python_bin: str, timeout: int) -> Result:
    """One attempt. Output is captured rather than streamed: under concurrency
    interleaved streams are unreadable, and the tail is what makes a failure
    diagnosable from the report alone."""
    start = time.perf_counter()
    try:
        completed = subprocess.run(
            # -u keeps the child's stdout unbuffered: without it a timed-out
            # script's partial output dies with the kill, and a timeout is
            # exactly when you want to see how far it got.
            [python_bin, "-u", "--", script.as_posix()],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            errors="replace",
            text=True,
            timeout=timeout if timeout > 0 else None,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        partial = _as_text(exc.stdout) + _as_text(exc.stderr)
        return Result(
            script=script.as_posix(),
            status="TIMEOUT",
            returncode=124,
            duration_seconds=round(time.perf_counter() - start, 2),
            error=f"exceeded {timeout}s",
            output_tail=partial.splitlines()[-FAILURE_TAIL_LINES:],
        )
    except OSError as exc:
        return Result(
            script=script.as_posix(),
            status="FAIL",
            returncode=1,
            duration_seconds=round(time.perf_counter() - start, 2),
            error=str(exc),
        )

    duration = round(time.perf_counter() - start, 2)
    combined = _as_text(completed.stdout) + "\n" + _as_text(completed.stderr)
    logged = RUN_ERROR.search(re.sub(r"\x1b\[[\d;]*m", "", combined))
    if completed.returncode == 0 and not logged:
        return Result(script.as_posix(), "PASS", 0, duration)
    return Result(
        script=script.as_posix(),
        status="FAIL",
        returncode=completed.returncode,
        duration_seconds=duration,
        error=logged.group().strip()[:200]
        if logged
        else _first_exception_line(combined),
        output_tail=combined.splitlines()[-FAILURE_TAIL_LINES:],
    )


def run_with_retries(
    script: Path, python_bin: str, timeout: int, retries: int
) -> Result:
    result = run_once(script, python_bin, timeout)
    attempt = 1
    while not result.ok and attempt <= retries:
        attempt += 1
        result = run_once(script, python_bin, timeout)
    result.attempts = attempt
    return result


def render_summary(results: List[Result], root: Path) -> None:
    table = Table(title="Cookbook run", header_style="bold")
    table.add_column("Script", overflow="fold")
    table.add_column("Status", justify="center")
    table.add_column("Time", justify="right")
    table.add_column("Why it failed", overflow="fold")

    for result in results:
        style = {"PASS": "green", "FAIL": "red", "TIMEOUT": "yellow"}[result.status]
        try:
            name = Path(result.script).relative_to(root).as_posix()
        except ValueError:
            name = result.script
        retry_note = "" if result.attempts == 1 else f" (x{result.attempts})"
        table.add_row(
            name,
            f"[{style}]{result.status}[/{style}]{retry_note}",
            f"{result.duration_seconds}s",
            Text(result.error or ""),
        )
    console.print(table)

    failed = [r for r in results if not r.ok]
    passed = len(results) - len(failed)
    total_time = round(sum(r.duration_seconds for r in results), 1)
    console.print(
        f"\n[bold]{passed}/{len(results)} passed[/bold] in {total_time}s"
        + (f"  [red]{len(failed)} failed[/red]" if failed else "")
    )
    # The tail is the point: a failure should be diagnosable without re-running.
    for result in failed:
        console.print(f"\n[red]{'-' * 70}[/red]\n[red]{result.script}[/red]")
        for line in result.output_tail:
            console.print(f"  {line}", highlight=False, markup=False)


@app.command(help=__doc__)
def main(
    target: Path = typer.Argument(
        ..., exists=True, help="Folder to preview or batch, or one explicit .py file."
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Show selected and skipped files with reasons. Run nothing.",
    ),
    batch: bool = typer.Option(
        False, "--batch", help="Run reviewed local examples from batch.txt."
    ),
    include_models: bool = typer.Option(
        False,
        "--include-models",
        help="Include reviewed model examples in a folder selection. May incur charges.",
    ),
    recursive: bool = typer.Option(
        False, "--recursive", "-r", help="Include subfolders."
    ),
    pattern: Optional[str] = typer.Option(
        None, "--pattern", help="Only run files matching a glob, e.g. basic.py"
    ),
    concurrency: int = typer.Option(
        1, "--concurrency", "-c", min=1, help="Scripts to run at once."
    ),
    timeout_seconds: int = typer.Option(
        1800, "--timeout-seconds", min=0, help="Per-script timeout. 0 disables."
    ),
    retries: int = typer.Option(
        0, "--retries", min=0, help="Retries for a failing script."
    ),
    python_bin: Optional[str] = typer.Option(
        None, "--python-bin", help="Defaults to .venvs/demo/bin/python."
    ),
    json_report: Optional[Path] = typer.Option(
        None, "--json-report", help="Write machine-readable results after execution."
    ),
    list_only: bool = typer.Option(
        False, "--list", help="List what would run, then exit."
    ),
) -> None:
    if target.is_file():
        if target.suffix != ".py" or target.is_symlink():
            raise typer.BadParameter("Choose a regular .py file.")
        if batch or include_models or recursive or pattern is not None:
            raise typer.BadParameter(
                "Folder options cannot be used with an explicit file."
            )
        directory = target.parent
        plan = [
            Selection(
                target, True, "explicit file - may make paid calls or change data"
            )
        ]
    else:
        if not (batch or dry_run or list_only):
            raise typer.BadParameter(
                "Preview a folder with --dry-run or run reviewed examples with --batch."
            )
        directory = target
        try:
            plan = discover(directory, recursive, pattern, include_models)
        except (OSError, ValueError) as exc:
            raise typer.BadParameter(str(exc)) from exc

    scripts = [item.script for item in plan if item.selected]
    skipped = [item for item in plan if not item.selected]
    if dry_run:
        for item in plan:
            action = "RUN" if item.selected else "SKIP"
            typer.echo(f"{action} {item.script} ({item.reason})")
        typer.echo(
            f"Dry run: {len(scripts)} selected, {len(skipped)} skipped. No scripts executed."
        )
        return
    if list_only:
        for script in scripts:
            typer.echo(script.as_posix())
        return
    if not scripts:
        typer.echo("No eligible scripts. Use --dry-run to see why.", err=True)
        raise typer.Exit(1)
    if skipped:
        typer.echo(f"Skipped {len(skipped)} files. Use --dry-run for details.")

    interpreter = resolve_python(python_bin)
    console.print(
        f"[bold]{len(scripts)}[/bold] script(s) - {interpreter} - "
        f"timeout {timeout_seconds or 'off'}s - concurrency {concurrency}\n"
    )

    results: List[Result] = []
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("running", total=len(scripts))
        if concurrency == 1:
            for script in scripts:
                progress.update(task, description=script.name)
                results.append(
                    run_with_retries(script, interpreter, timeout_seconds, retries)
                )
                progress.advance(task)
        else:
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                futures = {
                    pool.submit(
                        run_with_retries, script, interpreter, timeout_seconds, retries
                    ): script
                    for script in scripts
                }
                for future in as_completed(futures):
                    results.append(future.result())
                    progress.update(task, description=futures[future].name)
                    progress.advance(task)
            results.sort(key=lambda item: item.script)

    render_summary(results, directory)

    if json_report:
        json_report.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "directory": directory.resolve().as_posix(),
            "python_bin": interpreter,
            "timeout_seconds": timeout_seconds,
            "concurrency": concurrency,
            "summary": {
                "total": len(results),
                "passed": sum(1 for item in results if item.ok),
                "failed": sum(1 for item in results if item.status == "FAIL"),
                "timed_out": sum(1 for item in results if item.status == "TIMEOUT"),
            },
            "skipped": [
                {"script": str(item.script), "reason": item.reason} for item in skipped
            ],
            "results": [asdict(item) for item in results],
        }
        json_report.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        console.print(f"\nReport: {json_report}")

    raise typer.Exit(0 if all(item.ok for item in results) else 1)


if __name__ == "__main__":
    app()
