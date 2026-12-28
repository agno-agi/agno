"""The runner's tests only execute temporary Python files."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from rich.text import Text
from typer.testing import CliRunner

from cookbook.scripts import cookbook_runner as runner

cli = CliRunner()


@pytest.fixture
def examples(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "cookbook"
    root.mkdir()
    batch = root / "batch.txt"
    batch.write_text("local local.py Temporary state\nmodel model.py Test provider\n")
    monkeypatch.setattr(runner, "COOKBOOK", root)
    monkeypatch.setattr(runner, "BATCH_FILE", batch)

    for name in ("local", "model", "unlisted"):
        (root / f"{name}.py").write_text(
            "from pathlib import Path\n"
            "if __name__ == '__main__':\n"
            "    Path(__file__).with_suffix('.ran').touch()\n"
        )
    return root


def test_checked_in_batch_matches_runnable_scripts() -> None:
    # Check for stale paths and new exclusions without importing any examples.
    entries = runner.read_batch()
    assert any(mode == "local" for mode, _ in entries.values())
    for path in entries:
        script = runner.COOKBOOK / path
        plan = runner.discover(script.parent, False, script.name, True)
        assert len(plan) == 1 and plan[0].selected, (path, plan)


def test_folder_requires_opt_in_even_with_pattern(examples: Path) -> None:
    result = cli.invoke(runner.app, [str(examples), "--pattern", "local.py"])
    assert result.exit_code == 2
    assert "--dry-run" in Text.from_ansi(result.output).plain
    assert not list(examples.glob("*.ran"))


def test_preview_and_list_never_execute(examples: Path) -> None:
    args = [str(examples), "--batch", "--include-models"]
    preview = cli.invoke(runner.app, [*args, "--dry-run"])
    assert preview.exit_code == 0
    assert "2 selected, 1 skipped" in preview.output
    assert "unlisted.py (not in batch.txt)" in preview.output
    assert "model.py (model - Test provider)" in preview.output
    listing = cli.invoke(runner.app, [*args, "--list"])
    assert listing.exit_code == 0
    assert listing.output.splitlines() == [
        str(examples / f"{name}.py") for name in ("local", "model")
    ]
    assert not list(examples.glob("*.ran"))


@pytest.mark.parametrize("include_models", [True, False])
def test_batch_only_runs_selected_files(examples: Path, include_models: bool) -> None:
    report = examples / "report.json"
    args = [
        str(examples),
        "--batch",
        "--pattern",
        "*.py",
        "-c",
        "2",
        "--python-bin",
        sys.executable,
        "--json-report",
        str(report),
    ]
    if include_models:
        args.append("--include-models")
    result = cli.invoke(runner.app, args)
    assert result.exit_code == 0, result.output
    assert (examples / "local.ran").exists()
    assert (examples / "model.ran").exists() == include_models
    assert not (examples / "unlisted.ran").exists()
    payload = json.loads(report.read_text())
    assert payload["summary"]["passed"] == (2 if include_models else 1)
    assert len(payload["skipped"]) == (1 if include_models else 2)


def test_pattern_cannot_authorize_a_file(examples: Path) -> None:
    result = cli.invoke(
        runner.app, [str(examples), "--batch", "--pattern", "unlisted.py"]
    )
    assert result.exit_code == 1
    assert "No eligible scripts" in result.output
    assert not list(examples.glob("*.ran"))


def test_explicit_file_can_run_individually(examples: Path) -> None:
    args = [str(examples / "unlisted.py"), "--python-bin", sys.executable]
    assert cli.invoke(runner.app, [*args, "--dry-run"]).exit_code == 0
    assert not list(examples.glob("*.ran"))
    assert cli.invoke(runner.app, args).exit_code == 0
    assert (examples / "unlisted.ran").exists()


def test_recursive_batch_rejects_support_files_and_symlinks(examples: Path) -> None:
    source = (examples / "local.py").read_text()
    names = [
        "tests/demo.py",
        "scripts/runner.py",
        "09_archive/old.py",
        "test_client.py",
        "utils.py",
        "_helper.py",
        "data/export.py",
        "app_server.py",
        "link.py",
    ]
    for name in names[:-1]:
        script = examples / name
        script.parent.mkdir(exist_ok=True)
        script.write_text(source)
    (examples / "link.py").symlink_to(examples / "unlisted.py")
    (examples / "batch.txt").write_text(
        "".join(f"local {name} Test\n" for name in names)
    )
    plan = runner.discover(examples, True, None, True)
    assert len(plan) == len(names) + 3
    assert not any(item.selected for item in plan)


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        ("if __name__ == '__main__': os.serve()", "individual review"),
        ("if __name__ == '__main__': input()", "individual review"),
        ("if __name__ == '__main__': db.drop()", "individual review"),
        ("if __name__ == '__main__': Agent()", "possible model call"),
        ("agent.run()\nif __name__ == '__main__': pass", "import time"),
        (
            "client.files.upload(file=path)\nif __name__ == '__main__': main()",
            "import time",
        ),
        ("memory_manager.clear()\nif __name__ == '__main__': main()", "import time"),
        ("print('unguarded')", "missing main guard"),
        ("if:", "cannot parse"),
    ],
)
def test_changed_entry_can_be_rejected(
    examples: Path, source: str, reason: str
) -> None:
    (examples / "local.py").write_text(source)
    [selection] = runner.discover(examples, False, "local.py", False)
    assert not selection.selected
    assert reason in selection.reason


@pytest.mark.parametrize(
    "error",
    [
        "ERROR    Error in Agent run: Connection error.",
        "ERROR    Error in Team run: OPENAI_API_KEY not set.",
        "ERROR    Error in Team task run (async stream): Timeout",
        "\x1b[31mERROR\x1b[0m    Model authentication error from OpenAI API: missing key",
        "ERROR    API connection error from OpenAI API: Connection error.",
        "ERROR    Error creating eval run: failed",
    ],
)
def test_logged_failure_with_zero_exit_code(tmp_path: Path, error: str) -> None:
    script = tmp_path / "example.py"
    script.write_text(
        f"import sys\nprint('partial', end='')\nprint({error!r}, file=sys.stderr)\n"
    )
    result = runner.run_once(script, sys.executable, 10)
    assert result.status == "FAIL"
    assert result.returncode == 0
    assert result.error and result.error.startswith("ERROR")
    assert error in result.output_tail


def test_logged_failure_affects_cli_exit_and_json(tmp_path: Path) -> None:
    script = tmp_path / "error.py"
    report = tmp_path / "results.json"
    script.write_text("print('ERROR   Error in Agent run: [/example]')\n")
    result = cli.invoke(
        runner.app,
        [str(script), "--python-bin", sys.executable, "--json-report", str(report)],
    )
    assert result.exit_code == 1
    assert json.loads(report.read_text())["summary"]["failed"] == 1


def test_intentional_errors_and_explanations_still_pass(tmp_path: Path) -> None:
    script = tmp_path / "example.py"
    script.write_text(
        "print('ERROR    Validation failed: expected')\nprint('Example: Error in Agent run: ...')\n"
    )
    assert runner.run_once(script, sys.executable, 10).ok


@pytest.mark.parametrize(
    "extra",
    ["local local.py Duplicate", "model ../other.py Outside", "typo script.py Unknown"],
)
def test_malformed_batch_stops_before_execution(
    examples: Path, extra: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Keep the filename on one line even when pytest uses a long temporary path.
    monkeypatch.chdir(examples)
    monkeypatch.setattr(runner, "BATCH_FILE", Path("batch.txt"))
    with (examples / "batch.txt").open("a") as batch:
        batch.write(extra + "\n")
    result = cli.invoke(runner.app, [str(examples), "--batch"])
    assert result.exit_code == 2
    assert "batch.txt" in Text.from_ansi(result.output).plain
    assert not list(examples.glob("*.ran"))


def test_batch_rejects_aliased_test_client(examples: Path) -> None:
    (examples / "local.py").write_text(
        "from fastapi.testclient import TestClient as Local\n"
        'if __name__ == "__main__":\n    Local(app)\n'
    )
    result = cli.invoke(runner.app, [str(examples), "--dry-run"])
    assert result.exit_code == 0
    assert "in-process test client" in result.output
