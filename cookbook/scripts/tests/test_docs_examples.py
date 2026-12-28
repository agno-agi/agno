"""Offline checks for the runnable documentation guides."""

import runpy
from pathlib import Path
from unittest.mock import patch

import pytest

DOCS = Path(__file__).resolve().parents[2] / "99_docs"
SETUP = DOCS / "sdk/setup"


def test_sorting_hat_can_only_inspect_sample_files(monkeypatch, tmp_path):
    from agno.agent import Agent

    monkeypatch.chdir(tmp_path)
    with patch.object(Agent, "print_response") as respond:
        example = runpy.run_path(str(SETUP / "sorting_hat.py"), run_name="__main__")
    respond.assert_called_once()
    workspace = example["sorting_hat"].tools[0]
    assert workspace.root == SETUP / "data"
    assert set(workspace.functions) == {"list_files", "read_file", "search_content"}
    assert "17:10" in workspace.read_file("itinerary.md")
    assert "train,42" in workspace.read_file("receipts.csv")


@pytest.mark.parametrize(
    "script",
    [SETUP / "workbench.py", DOCS.parent / "05_agent_os/00_quickstart/agno_assist.py"],
)
def test_setup_server_waits_for_launch(script, monkeypatch, tmp_path):
    uvicorn = pytest.importorskip("uvicorn")
    pytest.importorskip("agno.os")
    if script.name == "agno_assist.py":
        pytest.importorskip("agno.tools.mcp")

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with patch.object(uvicorn, "run") as serve:
        example = runpy.run_path(str(script))
        assert callable(example["create_app"])
        serve.assert_not_called()
        assert not (tmp_path / "tmp").exists()
        runpy.run_path(str(script), run_name="__main__")
    serve.assert_called_once()
    assert serve.call_args.kwargs == {"host": "127.0.0.1", "port": 7777}


@pytest.mark.parametrize(
    "name",
    [
        "telegram_bot",
        "telegram_draft",
        "telegram_research",
        "telegram_streaming",
        "telegram_team",
        "chat_memory",
    ],
)
def test_telegram_checks_settings_before_opening_storage(name, monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace

    pytest.importorskip("agno.os")
    folder = DOCS / "agent_os/interfaces"
    monkeypatch.syspath_prepend(str(folder))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(
        sys.modules, "agno.os.interfaces.telegram", SimpleNamespace(Telegram=None)
    )
    script = runpy.run_path(str(folder / f"{name}.py"))
    factory = script.get("create_app") or script["app"]
    args = ["telegram"] if name == "chat_memory" else []
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_TOKEN", raising=False)
    with pytest.raises(ValueError, match="APP_ENV"):
        factory(*args)
    monkeypatch.delenv("APP_ENV")
    with pytest.raises(ValueError, match="TELEGRAM_TOKEN"):
        factory(*args)
    monkeypatch.setenv("TELEGRAM_TOKEN", "fixture")
    with pytest.raises(ValueError, match="TELEGRAM_WEBHOOK_SECRET_TOKEN"):
        factory(*args)
    assert not list(tmp_path.rglob("*.db"))


def test_support_role_needs_no_model(monkeypatch, tmp_path, capsys):
    pytest.importorskip("agno.os")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    runpy.run_path(str(DOCS / "agent_os/access/support_role.py"), run_name="__main__")
    output = capsys.readouterr().out
    assert "support allowed" in output
    assert "internal blocked" in output


def test_supplier_review_combines_both_checks(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    script = DOCS / "tutorials/deep_research/review.py"
    runpy.run_path(str(script), run_name="__main__")
    output = capsys.readouterr().out
    assert "Alder Components" in output
    assert "gross margin was 30%" in output
    assert "42 of 50 orders arrived on time (84%)" in output
    assert "Request monthly delivery data" in output


def test_migration_preserves_run_order(monkeypatch, tmp_path, capsys):
    pytest.importorskip("sqlalchemy")
    monkeypatch.chdir(tmp_path)
    runpy.run_path(str(DOCS / "reference/migrations.py"), run_name="__main__")
    output = capsys.readouterr().out
    assert "Inside the session ['first', 'second']" in output
    assert "Separate rows ['first', 'second']" in output
    assert not list(tmp_path.rglob("*.db"))


def test_guide_scripts_are_discoverable():
    landing = (DOCS / "README.md").read_text()
    index = (DOCS / "INDEX.md").read_text()
    for guide in DOCS.glob("*/README.md"):
        assert f"]({guide.parent.name}/)" in landing, guide
    for script in DOCS.rglob("*.py"):
        if script.name.startswith("_"):
            continue
        assert script.parent != DOCS, script
        assert f"]({script.relative_to(DOCS).as_posix()})" in index, script
        assert script.name in (script.parent / "README.md").read_text(), script
        assert (script.parent / "TEST_LOG.md").is_file(), script
