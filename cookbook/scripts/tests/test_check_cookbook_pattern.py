"""Regression tests for the cookbook pattern checker."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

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


@pytest.mark.parametrize(
    "operation",
    [
        "Path('demo.md').write_text('demo')",
        "destination.write_bytes(content)",
        "os.remove(DB_FILE)",
        "os.unlink(path)",
        "db_file.unlink(missing_ok=True)",
        "Path('tmp').rmdir()",
        "os.removedirs(directory)",
        "shutil.rmtree(state_dir)",
        "memory_manager.clear()",
        "team.memory_manager.clear()",
        "db.clear()",
        "agent.db.clear()",
        "db.clear_memories()",
        "manager.clear_user_memories(user_id='demo')",
        "asyncio.run(manager.aclear_user_memories(user_id='demo'))",
        "manager.delete_user_memory(memory_id='demo')",
        "db.delete_user_memories(memory_ids=['demo'])",
        "agent.delete_session(session_id='demo')",
        "db.delete_sessions(session_ids=['demo'])",
        "asyncio.run(team.adelete_session(session_id='demo'))",
        "httpx.get(url)",
        "requests.post(url, data=data)",
        "db.insert(url=source)",
        "knowledge.insert_many(contents)",
        "knowledge.insert_many(paths=files)",
        "asyncio.run(kb.ainsert_many(urls=sites))",
        "download_knowledge_filters_sample_data(directory)",
        "samples.download_knowledge_filters_sample_data(directory)",
        "asyncio.run(kb.ainsert(remote_content=source))",
        "client.files.get(name=name)",
        "client.files.upload(file=path)",
        "client.caches.create(model=model)",
        "client.file_search_stores.create(config=options)",
        "client.file_search_stores.upload_to_file_search_store(file=path)",
    ],
)
def test_data_operations_in_module_setup(tmp_path: Path, operation: str) -> None:
    script = tmp_path / "demo.py"
    script.write_text(
        f'''"""Review a file."""
if enabled:
    result = {operation}
if __name__ == "__main__":
    result = {operation}
''',
        encoding="utf-8",
    )
    assert [(v.code, v.line) for v in checker.validate_file(script)] == [
        ("call_on_import", 3)
    ]


def test_unrelated_collection_operations_are_allowed(tmp_path: Path) -> None:
    script = tmp_path / "demo.py"
    script.write_text(
        '''"""Use default settings."""
values.insert(0, settings.get("mode"))
values.remove(item)
values.clear()
settings.cache.clear()
model = factory.create()
app = agent_os.get_app()
if __name__ == "__main__":
    agent_os.serve(app=app)
''',
        encoding="utf-8",
    )
    assert not checker.validate_file(script)


@pytest.mark.parametrize(
    ("setup", "call"),
    [
        ("from fastapi.testclient import TestClient", "TestClient(app)"),
        ("from starlette.testclient import TestClient as Local", "Local(app)"),
        ("import httpx as http", "http.ASGITransport(app=app)"),
        ("from httpx import ASGITransport as Local", "Local(app=app)"),
    ],
)
def test_reject_in_process_client_inside_helper(
    tmp_path: Path, setup: str, call: str
) -> None:
    path = tmp_path / "server.py"
    path.write_text(
        f'"""Local server."""\n{setup}\n\ndef run():\n    {call}\n\n'
        'if __name__ == "__main__":\n    run()\n'
    )
    assert [(v.code, v.line) for v in checker.validate_file(path)] == [
        ("in_process_client", 5)
    ]


def test_allow_protocol_client_and_mentions_of_test_tools(tmp_path: Path) -> None:
    path = tmp_path / "client.py"
    path.write_text(
        '"""Connect to a running server without TestClient or ASGITransport."""\n'
        'import httpx\nif __name__ == "__main__":\n    print(httpx.Client().get("http://localhost:7777/health"))\n'
    )
    assert not checker.validate_file(path)


def test_cookbooks_keep_test_clients_and_import_side_effects_out() -> None:
    root = CHECKER_PATH.parents[1]
    archive = root / "11_knowledge" / "09_archive"
    found = []
    for path in sorted(root.rglob("*.py")):
        if path.is_symlink() or path.is_relative_to(CHECKER_PATH.parent):
            continue
        if any(
            part.startswith(".") or part in {"venv", "site-packages"}
            for part in path.relative_to(root).parts
        ):
            continue
        for violation in checker.validate_file(path):
            # Historical examples still get the client check.
            if violation.code == "in_process_client" or (
                not path.is_relative_to(archive)
                and violation.code
                in {"syntax_error", "empty_main_gate", "call_on_import"}
            ):
                found.append(
                    f"{path.relative_to(root)}:{violation.line} {violation.message}"
                )
    assert not found, "\n".join(found)
