"""Regression tests for the cookbook pattern checker."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

CHECKER_PATH = Path(__file__).parents[1] / "check_cookbook_pattern.py"


def _load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_cookbook_pattern", CHECKER_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def _codes(path: Path) -> set[str]:
    return {violation.code for violation in checker.validate_file(path)}


def test_underscore_support_module_may_omit_main_gate(tmp_path: Path) -> None:
    support_module = tmp_path / "_client.py"
    support_module.write_text(
        '''"""Shared HTTP helpers."""

# ---------------------------------------------------------------------------
# Create Helpers
# ---------------------------------------------------------------------------

BASE_URL = "http://localhost:7777"

# ---------------------------------------------------------------------------
# Run Helpers
# ---------------------------------------------------------------------------


def get_base_url() -> str:
    return BASE_URL
''',
        encoding="utf-8",
    )

    assert _codes(support_module) == set()


def test_underscore_support_module_still_fails_other_rules(tmp_path: Path) -> None:
    support_module = tmp_path / "_client.py"
    support_module.write_text(
        """# ---------------------------------------------------------------------------
# Create Helpers
# ---------------------------------------------------------------------------

BASE_URL = "http://localhost:7777"

# ---------------------------------------------------------------------------
# Run Helpers
# ---------------------------------------------------------------------------
""",
        encoding="utf-8",
    )

    codes = _codes(support_module)
    assert "missing_docstring" in codes
    assert "missing_main_gate" not in codes


def test_runnable_module_still_requires_main_gate(tmp_path: Path) -> None:
    runnable_module = tmp_path / "example.py"
    runnable_module.write_text(
        '''"""Runnable example."""

# ---------------------------------------------------------------------------
# Create Example
# ---------------------------------------------------------------------------

message = "hello"

# ---------------------------------------------------------------------------
# Run Example
# ---------------------------------------------------------------------------


def run() -> None:
    print(message)
''',
        encoding="utf-8",
    )

    assert _codes(runnable_module) == {"missing_main_gate"}


def test_short_script_needs_no_banners(tmp_path: Path) -> None:
    script = tmp_path / "demo.py"
    script.write_text(
        '''"""Run a demo."""
agent = Agent(model="openai:gpt-6.1-terra")
if __name__ == "__main__":
    agent.print_response("Hello")
''',
        encoding="utf-8",
    )
    assert _codes(script) == set()


def test_text_in_docstring_is_not_a_main_guard(tmp_path: Path) -> None:
    script = tmp_path / "demo.py"
    script.write_text(
        '"""Example: if __name__ == "__main__": run()"""', encoding="utf-8"
    )
    assert _codes(script) == {"missing_main_gate"}


def test_empty_guard_does_not_hide_model_call(tmp_path: Path) -> None:
    script = tmp_path / "demo.py"
    script.write_text(
        '''"""Run a demo."""
agent.print_response("Hello")
if __name__ == "__main__":
    pass
''',
        encoding="utf-8",
    )
    assert {(v.code, v.line) for v in checker.validate_file(script)} == {
        ("call_on_import", 2),
        ("empty_main_gate", 3),
    }


def test_helper_checks_import_time_execution_only(tmp_path: Path) -> None:
    helper = tmp_path / "_helpers.py"
    helper.write_text(
        '''"""Shared helpers."""
def run():
    agent.print_response("Hello")

async def stream():
    await agent.aprint_response("Hello")

reset = lambda: db.drop()
if db.exists():
    db.drop()

def build(value=agent.print_response("Hello")):
    return value
''',
        encoding="utf-8",
    )
    assert [(v.code, v.line) for v in checker.validate_file(helper)] == [
        ("call_on_import", 10),
        ("call_on_import", 12),
    ]


def test_main_guard_skips_only_script_branch(tmp_path: Path) -> None:
    script = tmp_path / "server.py"
    script.write_text(
        '''"""Serve the app."""
app = agent_os.get_app()
if "__main__" == __name__:
    agent_os.serve(app=app)
else:
    db.drop_table("demo")
''',
        encoding="utf-8",
    )
    assert [(v.code, v.line) for v in checker.validate_file(script)] == [
        ("call_on_import", 6)
    ]


def test_recognizes_common_run_calls_without_matching_subprocess(
    tmp_path: Path,
) -> None:
    script = tmp_path / "demo.py"
    script.write_text(
        '''"""Run an agent."""
result = research_agent.run("Hello")
asyncio.run(team.arun("Hello"))
subprocess.run(["echo", "Hello"])
if __name__ == "__main__":
    workflow.run(result.content)
''',
        encoding="utf-8",
    )
    assert [(v.code, v.line) for v in checker.validate_file(script)] == [
        ("call_on_import", 2),
        ("call_on_import", 3),
    ]
