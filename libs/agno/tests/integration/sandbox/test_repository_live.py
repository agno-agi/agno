"""Opt-in public GitHub clone, without model calls or repository credentials."""

import json
import os
import subprocess

import pytest

from agno.sandbox.repository import TOKEN_VARIABLES, _aprepare


@pytest.mark.live
@pytest.mark.asyncio
@pytest.mark.skipif(os.environ.get("AGNO_TEST_LIVE_REPOSITORY") != "1", reason="Set AGNO_TEST_LIVE_REPOSITORY=1")
async def test_public_github_clone(tmp_path, monkeypatch):
    for name in TOKEN_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    configured = {"url": "https://github.com/octocat/Hello-World", "branch": "master"}
    native = tmp_path / "native"
    state = await _aprepare([configured], tmp_path / "workspace", native)
    checkout = tmp_path / "workspace" / "Hello-World"
    assert state["cwd"] == str(checkout)
    (entry,) = json.loads((native / "repositories.json").read_text())["repositories"]
    assert entry["url"] == configured["url"] and entry["branch"] == configured["branch"]
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    assert actual == entry["commit"]
    assert (checkout / "README").is_file()
