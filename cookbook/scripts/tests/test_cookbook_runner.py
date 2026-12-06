"""Regression tests for the cookbook runner."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

from typer.testing import CliRunner

RUNNER_PATH = Path(__file__).parents[1] / "cookbook_runner.py"


def _load_runner() -> ModuleType:
    spec = importlib.util.spec_from_file_location("cookbook_runner", RUNNER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load_runner()


def test_json_report_survives_brackets_in_failure_output(tmp_path: Path) -> None:
    """Bracketed text in captured output is data, not Rich markup (#12132).

    A failure whose traceback or stdout contains something like ``[/INST]`` used
    to raise a MarkupError while the summary was rendered, so the runner exited
    before writing ``--json-report``.
    """
    script = tmp_path / "example.py"
    script.write_text(
        'print("Prompt delimiter: [/INST]")\nraise ValueError("unexpected [/INST]")\n',
        encoding="utf-8",
    )
    report = tmp_path / "report.json"

    result = CliRunner().invoke(
        runner.app,
        [str(tmp_path), "--python-bin", sys.executable, "--json-report", str(report)],
    )

    assert result.exit_code == 1
    assert report.exists(), "the JSON report must be written even for a messy failure"
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["summary"]["failed"] == 1
    assert "[/INST]" in payload["results"][0]["error"]
