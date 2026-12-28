"""Check the framework examples without model calls or a listening server."""

import runpy
import sys
from pathlib import Path

import pytest

FRAMEWORKS = Path(__file__).resolve().parents[2] / "93_frameworks"


def test_shipping_reviewers_use_sample_data_and_read_tools():
    reviewers = runpy.run_path(str(FRAMEWORKS / "agent_os/_reviewers.py"))
    sample = FRAMEWORKS.parent / "06_coding_agents/data/sample_project"
    workspace = reviewers["agno_reviewer"]().tools[0]
    assert workspace.root == sample
    assert set(workspace.functions) == {"read_file", "list_files", "search_content"}
    assert "subtotal" in workspace.read_file("shipping.py")

    claude = reviewers["claude_reviewer"]()
    assert Path(claude.cwd) == sample
    assert claude.tools == claude.allowed_tools == ["Read"]
    assert claude.permission_mode == "dontAsk"


def test_mixed_server_starts_only_on_loopback(monkeypatch, tmp_path):
    uvicorn = pytest.importorskip("uvicorn")
    from agno.os import AgentOS

    folder = FRAMEWORKS / "agent_os"
    script = str(folder / "multi_framework_agentos.py")
    monkeypatch.syspath_prepend(str(folder))
    monkeypatch.chdir(tmp_path)
    monkeypatch.delitem(sys.modules, "_reviewers", raising=False)
    launches = []
    monkeypatch.setattr(AgentOS, "get_app", lambda self: self.agents)
    monkeypatch.setattr(
        uvicorn, "run", lambda agents, **kwargs: launches.append((agents, kwargs))
    )
    runpy.run_path(script)
    assert not launches and not (tmp_path / "tmp").exists()
    runpy.run_path(script, run_name="__main__")
    ((agents, options),) = launches
    assert [agent.name for agent in agents] == ["Agno Agent", "Claude Code Agent"]
    assert options == {"host": "127.0.0.1", "port": 7777}


def test_checkpoint_replay_and_fork(monkeypatch, capsys, tmp_path):
    pytest.importorskip("langgraph.graph")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    example = runpy.run_path(
        str(FRAMEWORKS / "langgraph/langgraph_time_travel.py"), run_name="__main__"
    )
    output = capsys.readouterr().out
    assert "Replay: Kyoto leaves from platform 3." in output
    assert "Fork: Tokyo leaves from platform 8." in output

    state = example["agent"].get_state(example["session_id"])
    assert [m.content for m in state.values["messages"]] == [
        "Tokyo",
        "Tokyo leaves from platform 8.",
    ]
