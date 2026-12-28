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
