"""Claude configuration contracts without model calls or an installed SDK."""

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Optional, get_args

import pytest

from agno.agents.claude import ClaudeAgent
from agno.agents.claude import agent as claude_module
from agno.db.sqlite import SqliteDb


@dataclass
class Options:
    model: Optional[str] = None
    effort: Optional[str] = None
    system_prompt: Any = None
    cwd: Any = None
    tools: Any = None
    allowed_tools: list = field(default_factory=list)
    disallowed_tools: list = field(default_factory=list)
    permission_mode: Optional[str] = None
    max_turns: Optional[int] = None
    max_budget_usd: Optional[float] = None
    mcp_servers: dict = field(default_factory=dict)
    setting_sources: Any = None
    strict_mcp_config: bool = False
    skills: Any = None
    plugins: list = field(default_factory=list)
    hooks: dict = field(default_factory=dict)
    env: dict = field(default_factory=dict)
    extra_args: dict = field(default_factory=dict)
    resume: Optional[str] = None
    session_id: Optional[str] = None
    continue_conversation: bool = False
    fork_session: bool = False
    include_partial_messages: bool = False
    can_use_tool: Any = None
    session_store: Any = None
    enable_file_checkpointing: bool = False


@pytest.fixture(autouse=True)
def options_sdk(monkeypatch):
    monkeypatch.setattr(claude_module, "_sdk", lambda: SimpleNamespace(ClaudeAgentOptions=Options))


def test_named_parameters_override_native_options_including_empty_values():
    source = Options(
        model="base-model",
        effort="low",
        tools=["Bash"],
        allowed_tools=["Bash"],
        disallowed_tools=["Edit"],
        system_prompt="base prompt",
        strict_mcp_config=True,
        setting_sources=["user"],
        mcp_servers={"server": {"command": "example"}},
        skills="all",
        plugins=[{"type": "local", "path": "."}],
        max_turns=5,
        max_budget_usd=1,
    )
    agent = ClaudeAgent(
        options=source,
        model="named-model",
        effort="medium",
        tools=[],
        allowed_tools=[],
        disallowed_tools=[],
        system_prompt="",
        strict_mcp_config=False,
        setting_sources=[],
        mcp_servers={},
        skills=[],
        plugins=[],
        max_turns=0,
        max_budget_usd=0,
    )
    resolved = agent._build_options()
    assert resolved.model == "named-model"
    assert resolved.effort == "medium"
    for name in ("tools", "allowed_tools", "disallowed_tools", "setting_sources", "skills", "plugins"):
        assert getattr(resolved, name) == []
    assert resolved.system_prompt == ""
    assert resolved.strict_mcp_config is False
    assert resolved.mcp_servers == {}
    assert resolved.max_turns == resolved.max_budget_usd == 0
    assert source.model == "base-model" and source.tools == ["Bash"]


def test_advanced_options_survive_and_each_run_gets_independent_containers():
    callback = object()
    server = object()
    source = Options(
        model="base-model",
        effort="high",
        hooks={"Stop": [callback]},
        mcp_servers={"sdk": {"type": "sdk", "instance": server}},
        plugins=[{"type": "local", "path": "./plugin"}],
        skills=["review"],
        system_prompt={"type": "preset", "preset": "claude_code"},
    )
    agent = ClaudeAgent(options=source)
    first = agent._build_options(streaming=True, resume="native-1")
    second = agent._build_options(streaming=False, resume="native-2")
    assert first.model == second.model == "base-model"
    assert first.effort == second.effort == "high"
    assert first.resume == "native-1" and second.resume == "native-2"
    assert first.include_partial_messages and not second.include_partial_messages
    assert source.resume is None and not source.include_partial_messages
    assert first.hooks["Stop"][0] is callback
    assert first.mcp_servers["sdk"]["instance"] is server
    first.hooks["Stop"].clear()
    first.mcp_servers["sdk"]["type"] = "changed"
    first.plugins[0]["path"] = "changed"
    assert second.hooks == source.hooks == {"Stop": [callback]}
    assert second.mcp_servers["sdk"]["type"] == source.mcp_servers["sdk"]["type"] == "sdk"
    assert second.plugins == source.plugins == [{"type": "local", "path": "./plugin"}]


def test_unknown_effort_is_refused_at_construction():
    with pytest.raises(ValueError, match="effort must be one of low, medium, high, xhigh, max, not 'minimal'"):
        ClaudeAgent(effort="minimal")


def test_effort_levels_match_the_sdk():
    sdk_types = pytest.importorskip("claude_agent_sdk.types")
    assert claude_module._EFFORT_LEVELS == get_args(sdk_types.EffortLevel)


def test_no_setting_sources_also_turns_off_auto_memory(monkeypatch):
    name = claude_module._AUTO_MEMORY_ENV
    monkeypatch.delenv(name, raising=False)
    assert name not in ClaudeAgent()._build_options().env
    assert name not in ClaudeAgent(setting_sources=["project"])._build_options().env
    assert ClaudeAgent(setting_sources=[])._build_options().env[name] == "1"
    # A value set in the agent's options or in this process's environment keeps its value.
    kept = ClaudeAgent(setting_sources=[], options=Options(env={name: "0"}))._build_options()
    assert kept.env[name] == "0"
    monkeypatch.setenv(name, "0")
    assert name not in ClaudeAgent(setting_sources=[])._build_options().env


def test_every_run_keeps_commands_and_subagents_in_the_foreground(monkeypatch):
    for name in claude_module._FOREGROUND_ENV:
        monkeypatch.delenv(name, raising=False)
    foreground = {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1", "BASH_MAX_TIMEOUT_MS": "7200000"}
    assert ClaudeAgent()._build_options().env == foreground
    source = Options(env={"KEEP": "1"}, tools=["Bash"], allowed_tools=["Bash"])
    resolved = ClaudeAgent(options=source)._build_options()
    assert resolved.env == {**foreground, "KEEP": "1"}
    assert source.env == {"KEEP": "1"}
    # Only the environment changes: the tools, and what Claude Code may do with them, stay as configured.
    assert resolved.tools == ["Bash"] and resolved.allowed_tools == ["Bash"]
    assert resolved.disallowed_tools == [] and resolved.hooks == {} and resolved.can_use_tool is None
    with pytest.warns(DeprecationWarning):
        legacy = ClaudeAgent(options_kwargs={"env": {"KEEP": "1"}})
    assert legacy._build_options().env == {**foreground, "KEEP": "1"}


def test_a_foreground_setting_that_is_already_set_keeps_its_value(monkeypatch):
    for name in claude_module._FOREGROUND_ENV:
        monkeypatch.delenv(name, raising=False)
    configured = ClaudeAgent(options=Options(env={"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "0"}))
    assert configured._build_options().env == {
        "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "0",
        "BASH_MAX_TIMEOUT_MS": "7200000",
    }
    # Claude Code inherits this process's environment, so a variable set there is not set again.
    monkeypatch.setenv("BASH_MAX_TIMEOUT_MS", "900000")
    assert ClaudeAgent()._build_options().env == {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"}


def test_an_empty_foreground_setting_counts_as_not_set(monkeypatch):
    foreground = {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1", "BASH_MAX_TIMEOUT_MS": "7200000"}
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS", "")
    monkeypatch.setenv("BASH_MAX_TIMEOUT_MS", "")
    assert ClaudeAgent()._build_options().env == foreground
    # An empty value in the options hides the one in this process's environment.
    monkeypatch.setenv("BASH_MAX_TIMEOUT_MS", "900000")
    assert ClaudeAgent(options=Options(env={"BASH_MAX_TIMEOUT_MS": ""}))._build_options().env == foreground


def test_a_kept_foreground_setting_is_logged(monkeypatch):
    for name in claude_module._FOREGROUND_ENV:
        monkeypatch.delenv(name, raising=False)
    logged = []
    monkeypatch.setattr(claude_module, "log_debug", logged.append)
    ClaudeAgent()._build_options()
    # A value equal to the agent's own setting is not worth a line.
    ClaudeAgent(options=Options(env={"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"}))._build_options()
    assert logged == []
    monkeypatch.setenv("BASH_MAX_TIMEOUT_MS", "900000")
    ClaudeAgent(options=Options(env={"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "0"}))._build_options()
    assert logged == [
        "ClaudeAgent keeps CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=0; its own setting would be 1",
        "ClaudeAgent keeps BASH_MAX_TIMEOUT_MS=900000; its own setting would be 7200000",
    ]


def test_the_foreground_settings_reach_the_sdk_options(monkeypatch):
    sdk = pytest.importorskip("claude_agent_sdk")
    monkeypatch.setattr(claude_module, "_sdk", lambda: sdk)
    for name in claude_module._FOREGROUND_ENV:
        monkeypatch.delenv(name, raising=False)
    options = ClaudeAgent(options=sdk.ClaudeAgentOptions(env={"KEEP": "1"}))._build_options()
    assert options.env == {**claude_module._FOREGROUND_ENV, "KEEP": "1"}


def test_named_collections_are_not_mutated():
    tools = ["Read"]
    plugins = [{"type": "local", "path": "./plugin"}]
    agent = ClaudeAgent(tools=tools, plugins=plugins)
    resolved = agent._build_options()
    resolved.tools.append("Bash")
    resolved.plugins[0]["path"] = "changed"
    assert tools == ["Read"]
    assert plugins == [{"type": "local", "path": "./plugin"}]


def test_legacy_dictionary_warns_and_preserves_precedence():
    with pytest.warns(DeprecationWarning, match="options_kwargs"):
        agent = ClaudeAgent(model="named", options_kwargs={"model": "legacy", "tools": []})
    assert agent._build_options().model == "legacy"
    assert agent._build_options().tools == []


def test_ambiguous_or_untyped_options_fail_early():
    with pytest.raises(ValueError, match="not both"):
        ClaudeAgent(options=Options(), options_kwargs={"model": "legacy"})
    with pytest.raises(TypeError, match="ClaudeAgentOptions instance"):
        ClaudeAgent(options={"model": "wrong type"})


@pytest.mark.parametrize(
    "name,value",
    [
        ("resume", "native"),
        ("session_id", "native"),
        ("continue_conversation", True),
        ("fork_session", True),
    ],
)
@pytest.mark.parametrize("legacy", [False, True])
def test_native_session_selection_cannot_override_agno(name, value, legacy):
    with pytest.raises(ValueError, match=f"manages {name}"):
        if legacy:
            with pytest.warns(DeprecationWarning):
                ClaudeAgent(options_kwargs={name: value})
        else:
            ClaudeAgent(options=Options(**{name: value}))


@pytest.mark.parametrize("flag", ["resume", "session-id", "continue", "fork-session", "include-partial-messages"])
def test_raw_cli_flags_cannot_bypass_runtime_configuration(flag):
    with pytest.raises(ValueError, match="manages extra_args"):
        ClaudeAgent(options=Options(extra_args={flag: "value"}))


def test_mutating_native_options_after_construction_still_checks_conflicts():
    source = Options()
    agent = ClaudeAgent(options=source)
    source.resume = "other-session"
    with pytest.raises(ValueError, match="manages resume"):
        agent._build_options(resume="agno-selected")


def test_streaming_defaults_and_conflicts():
    agent = ClaudeAgent(options=Options())
    assert agent._build_options(streaming=True).include_partial_messages is True
    source = Options(include_partial_messages=True)
    agent = ClaudeAgent(options=source)
    assert agent._build_options(streaming=True).include_partial_messages is True
    with pytest.raises(ValueError, match="stream="):
        agent._build_options(streaming=False)
    with pytest.warns(DeprecationWarning):
        legacy = ClaudeAgent(options_kwargs={"include_partial_messages": False})
    with pytest.raises(ValueError, match="stream="):
        legacy._build_options(streaming=True)


def test_typed_session_store_and_checkpointing_preserve_storage_contract(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    store = object()
    custom = ClaudeAgent(id="a", db=db, options=Options(session_store=store))
    assert custom._transcript_store("session") is None
    assert custom._build_options(agno_session_id="session").session_store is store
    checkpointing = ClaudeAgent(id="a", db=db, options=Options(enable_file_checkpointing=True))
    assert checkpointing._transcript_store("session") is None
    assert checkpointing._build_options(agno_session_id="session").session_store is None
    normal = ClaudeAgent(id="a", db=db, options=Options())
    injected = normal._build_options(agno_session_id="session").session_store
    assert injected is not None
    assert normal.options.session_store is None


def test_sdk_is_still_optional_until_needed(monkeypatch):
    def missing_sdk():
        raise ImportError("SDK is not installed")

    monkeypatch.setattr(claude_module, "_sdk", missing_sdk)
    agent = ClaudeAgent(model="example", tools=[])
    with pytest.raises(ImportError, match="SDK is not installed"):
        agent._build_options()


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["native", "named", "legacy", "relative"])
async def test_media_uses_resolved_sdk_workspace(tmp_path, monkeypatch, source):
    from pathlib import Path

    from agno.media import File

    monkeypatch.chdir(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    config = {"options": Options(cwd=str(workspace))}
    if source == "named":
        config = {"cwd": str(workspace), "options": Options(cwd=str(tmp_path / "ignored"))}
    elif source == "legacy":
        config = {"cwd": str(tmp_path / "ignored"), "options_kwargs": {"cwd": str(workspace)}}
    elif source == "relative":
        config = {"cwd": "workspace"}
    agent = ClaudeAgent(**config)
    seen = []

    async def query(input, history, **kwargs):
        native_workspace = Path(agent._build_options().cwd).resolve()
        attachment = native_workspace / ".agno/uploads/media-run/notes.txt"
        assert attachment.read_bytes() == b"payload"
        assert str(attachment) in input
        seen.append(attachment)
        yield "ok"

    monkeypatch.setattr(agent, "_aquery_sdk", query)
    messages = [
        message
        async for message in agent._aquery(
            "Read it",
            None,
            streaming=False,
            run_id="media-run",
            media={"files": [File(content=b"payload", filename="notes.txt")]},
        )
    ]
    assert messages == ["ok"] and len(seen) == 1
    assert not seen[0].exists()
    assert not (tmp_path / ".agno").exists()
