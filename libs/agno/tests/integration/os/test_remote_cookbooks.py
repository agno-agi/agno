"""Keep discovery separate from model runs in the remote agent cookbook."""

import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agno.agent import RemoteAgent

EXAMPLE = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/20_remote/remote_agent.py"


@pytest.mark.parametrize("gateway,port", [(False, 7780), (True, 7777)])
def test_describe_only_reads_config(gateway, port, monkeypatch, capsys):
    async def describe(agent):
        assert agent.base_url == f"http://127.0.0.1:{port}"
        assert agent.agent_id == "assistant-agent"
        return SimpleNamespace(name="Remote Assistant", id=agent.agent_id, description="Use a calculator.")

    run = AsyncMock()
    monkeypatch.setattr(RemoteAgent, "get_agent_config", describe)
    monkeypatch.setattr(RemoteAgent, "arun", run)
    monkeypatch.setattr(sys, "argv", [str(EXAMPLE), "--describe"] + (["--gateway"] if gateway else []))
    runpy.run_path(str(EXAMPLE), run_name="__main__")
    output = capsys.readouterr().out
    assert "Remote Assistant" in output and "assistant-agent" in output and "Use a calculator." in output
    run.assert_not_called()
