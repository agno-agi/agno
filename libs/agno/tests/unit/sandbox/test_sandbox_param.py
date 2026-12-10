import asyncio
import warnings
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel

from agno.agent import Agent
from agno.agents._config import agent_dataclass
from agno.agents.base import BaseExternalAgent
from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.run.agent import RunContentEvent, RunOutput
from agno.run.base import RunStatus
from agno.run.status_persist import queue_terminal_writer
from agno.sandbox import Sandbox, SandboxEnv, _harness
from agno.sandbox.docker import DockerSandbox
from agno.sandbox.fixture import FixtureAgent


class FakeSandbox(Sandbox):
    def __init__(self, env=None, network="isolated"):
        self.env = env
        self.network = network

    async def acreate(self, session_id, *, agent_id=None, generation=1, env=None):
        raise NotImplementedError

    async def aget(self, provider_ref):
        raise NotImplementedError

    async def aexec(self, handle, command, **kwargs):
        raise NotImplementedError

    async def astop(self, handle):
        raise NotImplementedError

    async def adestroy(self, handle):
        raise NotImplementedError


class FakeCoordinator:
    def __init__(self):
        self.calls = []
        self.stream_closed = False

    @staticmethod
    def _result(session_id, execution):
        # The runtime returns structured output as a JSON value, never the caller's model.
        structured = execution["config"].get("output_schema") is not None
        return RunOutput(
            run_id=execution["run_id"],
            session_id=session_id,
            agent_id=execution["agent_id"],
            status=RunStatus.completed,
            content={"answer": "done"} if structured else "done",
        )

    async def arun(self, session_id, **execution):
        self.calls.append((session_id, execution))
        return self._result(session_id, execution)

    async def astream(self, session_id, **execution):
        self.calls.append((session_id, execution))
        try:
            yield RunContentEvent(run_id=execution["run_id"], content="one")
            yield RunContentEvent(run_id=execution["run_id"], content="two")
            yield self._result(session_id, execution)
        finally:
            self.stream_closed = True


@pytest.fixture
def coordinator(monkeypatch):
    fake = FakeCoordinator()
    monkeypatch.setattr(_harness, "coordinator", lambda agent: fake)
    return fake


@pytest.fixture
def sandbox():
    return FakeSandbox()


@pytest.mark.asyncio
async def test_claude_settings_travel_as_json(coordinator, sandbox, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "host-key")
    # Only the key set here may travel; a token in the environment would be forwarded too.
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    agent = ClaudeAgent(
        id="coder", effort="medium", permission_mode="acceptEdits", allowed_tools=["Read"], max_turns=3, sandbox=sandbox
    )
    result = await agent.arun("hello", session_id="s1")
    assert result.content == "done"
    session_id, execution = coordinator.calls[0]
    assert (session_id, execution["agent_id"], execution["sdk"], execution["input"]) == (
        "s1",
        "coder",
        "claude",
        "hello",
    )
    assert execution["env"] == {"ANTHROPIC_API_KEY": "host-key"}
    config = execution["config"]
    assert config["effort"] == "medium"
    assert config["permission_mode"] == "acceptEdits"
    assert config["allowed_tools"] == ["Read"]
    assert config["max_turns"] == 3
    assert not {"id", "db", "sandbox", "store_events", "cwd", "retries"} & set(config)


@pytest.mark.asyncio
async def test_claude_oauth_token_is_forwarded_like_the_api_key(coordinator, sandbox, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth-token")
    agent = ClaudeAgent(id="coder", sandbox=sandbox)
    await agent.arun("hello", session_id="s1")
    _, execution = coordinator.calls[0]
    assert execution["env"] == {"CLAUDE_CODE_OAUTH_TOKEN": "oauth-token"}


def test_default_checkpoints_are_refused_under_a_queue_worker(tmp_path, monkeypatch):
    from agno.db.postgres import PostgresDb
    from agno.os import job_queue

    monkeypatch.setattr(_harness, "_DEFAULT_CHECKPOINTS", tmp_path / "default")
    monkeypatch.setattr(job_queue, "get_active_queue_worker", lambda: object())
    db = PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai")
    agent = ClaudeAgent(id="coder", db=db, sandbox=DockerSandbox("agno-sandbox:claude", network="isolated"))
    with pytest.raises(ValueError, match="checkpoints="):
        _harness.coordinator(agent)


def test_retain_checkpoints_is_validated_and_reaches_the_coordinator(tmp_path):
    from agno.db.postgres import PostgresDb
    from agno.sandbox.checkpoint import FileCheckpointStore

    for invalid in (0, -1, 1.5, True):
        with pytest.raises(ValueError, match="retain_checkpoints"):
            DockerSandbox("agno-sandbox:claude", retain_checkpoints=invalid)
    assert DockerSandbox("agno-sandbox:claude").retain_checkpoints == 3
    db = PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai")
    keep_all = DockerSandbox(
        "agno-sandbox:claude", network="isolated", checkpoints=FileCheckpointStore(tmp_path), retain_checkpoints=None
    )
    assert _harness.coordinator(ClaudeAgent(id="coder", db=db, sandbox=keep_all)).retain_checkpoints is None


def test_coordinator_registers_on_its_database_for_session_delete_cleanup(tmp_path):
    from agno.db.postgres import PostgresDb
    from agno.sandbox.checkpoint import FileCheckpointStore

    db = PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai")
    shared = DockerSandbox("agno-sandbox:claude", network="isolated", checkpoints=FileCheckpointStore(tmp_path))
    first = _harness.coordinator(ClaudeAgent(id="first", db=db, sandbox=shared))
    assert _harness.coordinator(ClaudeAgent(id="second", db=db, sandbox=shared)) is first
    assert db.sandbox_coordinators == [first] and first.agent_ids == {"first", "second"}


def test_agentos_with_a_durable_queue_refuses_default_checkpoints_at_startup(tmp_path):
    from agno.db.postgres import PostgresDb
    from agno.job_queue import QueueConfig
    from agno.os import AgentOS
    from agno.sandbox.checkpoint import FileCheckpointStore

    db = PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai")
    unset = ClaudeAgent(id="coder", db=db, sandbox=DockerSandbox("agno-sandbox:claude", network="isolated"))
    with pytest.raises(ValueError, match="checkpoints="):
        AgentOS(agents=[unset], db=db, queue=QueueConfig(durable=True), telemetry=False)
    named = DockerSandbox("agno-sandbox:claude", network="isolated", checkpoints=FileCheckpointStore(tmp_path))
    AgentOS(
        agents=[ClaudeAgent(id="coder", db=db, sandbox=named)], db=db, queue=QueueConfig(durable=True), telemetry=False
    )
    # Without a durable queue the host-local default stays allowed.
    AgentOS(agents=[unset], db=db, telemetry=False)


@pytest.mark.asyncio
async def test_sandbox_env_overrides_the_host_model_key(coordinator, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "host-key")
    agent = CodexAgent(id="coder", sandbox=FakeSandbox(env={"OPENAI_API_KEY": "scoped", "EXTRA": "1"}))
    await agent.arun("hello", session_id="s1")
    _, execution = coordinator.calls[0]
    assert execution["env"] == {"OPENAI_API_KEY": "scoped", "EXTRA": "1"}


@pytest.mark.asyncio
async def test_claude_on_bedrock_gets_no_host_key(coordinator, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "host-key")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth-token")
    bedrock = {"CLAUDE_CODE_USE_BEDROCK": "1", "AWS_REGION": "us-east-1"}
    agent = ClaudeAgent(id="coder", sandbox=FakeSandbox(env=bedrock))
    await agent.arun("hello", session_id="s1")
    _, execution = coordinator.calls[0]
    assert execution["env"] == bedrock


@pytest.mark.asyncio
async def test_codex_sandbox_mode_travels_with_its_new_name(coordinator, sandbox):
    agent = CodexAgent(id="coder", sandbox_mode="workspace-write", sandbox=sandbox)
    await agent.arun("hello", session_id="s1")
    _, execution = coordinator.calls[0]
    assert execution["sdk"] == "codex"
    assert execution["config"]["sandbox_mode"] == "workspace-write"


@pytest.mark.asyncio
async def test_stream_delegates_and_closes_the_coordinator_stream(coordinator, sandbox):
    agent = ClaudeAgent(id="coder", sandbox=sandbox)
    stream = agent.arun("hello", session_id="s1", stream=True)
    async for event in stream:
        assert event.content == "one"
        break
    await stream.aclose()
    assert coordinator.stream_closed


@pytest.mark.parametrize(
    "build, field",
    [
        (lambda sandbox: ClaudeAgent(cwd="/tmp", sandbox=sandbox), "cwd"),
        (lambda sandbox: ClaudeAgent(retries=2, sandbox=sandbox), "retries"),
        (lambda sandbox: CodexAgent(codex_bin="/usr/bin/codex", sandbox=sandbox), "codex_bin"),
        (lambda sandbox: CodexAgent(env={"A": "1"}, sandbox=sandbox), "env"),
    ],
)
def test_host_only_settings_are_rejected(sandbox, build, field):
    with pytest.raises(ValueError, match="Not supported with sandbox=: " + field):
        build(sandbox)


def test_non_json_setting_is_rejected_by_name(sandbox):
    with pytest.raises(ValueError, match="'mcp_servers' must be a JSON value"):
        ClaudeAgent(mcp_servers=Path("servers.json"), sandbox=sandbox)


def test_sandboxed_agent_requires_postgres(sandbox):
    with pytest.raises(ValueError, match="requires a PostgresDb"):
        ClaudeAgent(db=MagicMock(), sandbox=sandbox)


def test_agentos_rejects_a_sandboxed_agent_without_postgres_at_startup(sandbox):
    from agno.os import AgentOS

    with pytest.raises(ValueError, match="requires a PostgresDb"):
        AgentOS(agents=[ClaudeAgent(id="coder", sandbox=sandbox)], telemetry=False)


def test_adapter_without_a_sandbox_runtime_is_rejected(sandbox):
    @agent_dataclass
    class HostOnlyAgent(BaseExternalAgent):
        pass

    with pytest.raises(ValueError, match="HostOnlyAgent cannot run in a sandbox"):
        HostOnlyAgent(sandbox=sandbox)


def test_fixture_harness_requires_runtime_opt_in(sandbox):
    with pytest.raises(ValueError, match="explicit test-runtime opt-in"):
        FixtureAgent(sandbox=sandbox)
    opted_in = FakeSandbox(env={"AGNO_SANDBOX_TEST_RUNTIME": "1"})
    assert FixtureAgent(sandbox=opted_in).sandbox is opted_in


def test_unreachable_model_network_is_warned(monkeypatch):
    warned = []
    monkeypatch.setattr(_harness, "log_warning", warned.append)
    ClaudeAgent(sandbox=DockerSandbox("agno-sandbox:claude"))
    assert warned and "network='isolated'" in warned[0]


def test_docker_sandbox_carries_harness_settings():
    store = MagicMock()
    sandbox = DockerSandbox("agno-sandbox:claude", checkpoints=store, env={"A": "1"}, execution_timeout=60)
    assert (sandbox.checkpoints, sandbox.env, sandbox.execution_timeout) == (store, {"A": "1"}, 60)
    assert type(sandbox.checkpoint_transfer(store)).__name__ == "DockerCheckpointTransfer"
    with pytest.raises(ValueError, match="execution timeout"):
        DockerSandbox("agno-sandbox:claude", execution_timeout=0)


def test_agentcore_sandbox_carries_harness_settings():
    pytest.importorskip("boto3")
    from agno.sandbox.agentcore import AgentCoreSandbox

    arn = "arn:aws:bedrock-agentcore:us-east-1:123456789012:runtime/agno_sandbox-abc123"
    store = MagicMock()
    sandbox = AgentCoreSandbox(arn, checkpoints=store, env={"A": "1"}, execution_timeout=60)
    assert (sandbox.checkpoints, sandbox.env, sandbox.execution_timeout) == (store, {"A": "1"}, 60)
    assert type(sandbox.checkpoint_transfer(store)).__name__ == "AgentCoreCheckpointTransfer"
    assert ClaudeAgent(id="coder", sandbox=sandbox).sandbox is sandbox
    with pytest.raises(ValueError, match="shorter than the lifetime"):
        AgentCoreSandbox(arn, lifetime=600, execution_timeout=600)


@pytest.mark.asyncio
async def test_unsupported_run_options_are_rejected(coordinator, sandbox):
    agent = ClaudeAgent(id="coder", sandbox=sandbox)
    with pytest.raises(ValueError, match="Unsupported sandbox run options: dependencies"):
        await agent.arun("hello", session_id="s1", dependencies={"a": 1})


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_dependencies_reach_the_sandbox_as_the_block_an_agent_adds(coordinator, sandbox, stream):
    agent = ClaudeAgent(id="coder", sandbox=sandbox)
    options = dict(session_id="s1", dependencies={"channel": "#general"}, add_dependencies_to_context=True)
    if stream:
        [event async for event in agent.arun("hello", stream=True, **options)]
    else:
        await agent.arun("hello", **options)
    _, execution = coordinator.calls[0]
    assert execution["input"] == 'hello\n\n<additional context>\n{\n  "channel": "#general"\n}\n</additional context>'


def test_codex_string_sandbox_is_a_deprecated_alias_for_sandbox_mode():
    with pytest.warns(DeprecationWarning, match="use sandbox_mode") as record:
        agent = CodexAgent(sandbox="read-only")
    assert record[0].filename == __file__
    assert agent.sandbox_mode == "read-only"
    assert agent.sandbox is None


def test_codex_rejects_both_sandbox_spellings():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        with pytest.raises(ValueError, match="not both sandbox and sandbox_mode"):
            CodexAgent(sandbox="read-only", sandbox_mode="read-only")


def test_native_agent_sandbox_is_not_supported_yet(sandbox):
    with pytest.raises(NotImplementedError, match="ClaudeAgent\\(sandbox=...\\)"):
        Agent(sandbox=sandbox)


def test_queue_terminal_writer_exists_only_with_a_sandbox(sandbox):
    assert queue_terminal_writer(ClaudeAgent(id="coder")) is None
    assert queue_terminal_writer(MagicMock()) is None
    assert queue_terminal_writer(ClaudeAgent(id="coder", sandbox=sandbox)) is not None


@pytest.mark.asyncio
async def test_queue_terminal_bypasses_an_unusable_bindings_table(sandbox, monkeypatch):
    from agno.db.postgres import PostgresDb
    from agno.run.status_persist import RunPersistOutcome
    from agno.sandbox.base import SandboxError

    db = MagicMock(spec=PostgresDb)
    db.update_run_in_session.return_value = RunPersistOutcome.MISSING
    agent = ClaudeAgent(id="coder", db=db, sandbox=sandbox)
    fake = MagicMock()

    async def refuse():
        raise SandboxError("Sandbox table ai.bindings does not reference run table ai.runs; drop or rename")

    fake.store._ensure_tables = refuse
    fake._aterminate = MagicMock(side_effect=AssertionError("no compute to retire"))
    monkeypatch.setattr(_harness, "coordinator", lambda agent: fake)
    job = {"id": "run-1", "session_id": "s", "user_id": "u", "attempt": 2}
    outcome = await _harness.apersist_queue_terminal(agent, job, "boom", "error", None)
    assert outcome is RunPersistOutcome.MISSING
    db.update_run_in_session.assert_called_once_with(
        session_id="s",
        run_id="run-1",
        fields={"status": "ERROR"},
        expected_attempt=2,
        user_id="u",
        content_if_absent="boom",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("usable", [True, False])
async def test_queue_terminal_passes_on_the_cause_and_the_reply_of_a_lost_worker(sandbox, monkeypatch, usable):
    from unittest.mock import AsyncMock

    from agno.db.postgres import PostgresDb
    from agno.run.status_persist import RunPersistOutcome
    from agno.sandbox.base import SandboxError

    db = MagicMock(spec=PostgresDb)
    db.update_run_in_session.return_value = RunPersistOutcome.UPDATED
    agent = ClaudeAgent(id="coder", db=db, sandbox=sandbox)
    fake = MagicMock()
    fake.store._ensure_tables = AsyncMock(side_effect=None if usable else SandboxError("unusable bindings table"))
    fake._aterminate = AsyncMock(return_value=RunPersistOutcome.UPDATED)
    monkeypatch.setattr(_harness, "coordinator", lambda agent: fake)
    job = {"id": "run-1", "session_id": "s", "user_id": "u", "attempt": 2}
    outcome = await _harness.apersist_queue_terminal(
        agent, job, "operator detail", "error", None, error_cause="worker_lost", content="plain reply"
    )
    assert outcome is RunPersistOutcome.UPDATED
    if usable:
        sent = fake._aterminate.await_args.kwargs
        assert (sent["reason"], sent["error_cause"], sent["content"]) == (
            "operator detail",
            "worker_lost",
            "plain reply",
        )
        db.update_run_in_session.assert_not_called()
    else:
        fake._aterminate.assert_not_awaited()
        sent = db.update_run_in_session.call_args.kwargs
        assert sent["fields"] == {"status": "ERROR", "error_cause": "worker_lost"}
        assert sent["content_if_absent"] == "plain reply"


def test_coordinator_is_built_once_per_sandbox_and_database(tmp_path, monkeypatch):
    from agno.db.postgres import PostgresDb
    from agno.db.utils import resolve_db_from_config
    from agno.registry import Registry
    from agno.sandbox.checkpoint import FileCheckpointStore

    monkeypatch.setattr(_harness, "_DEFAULT_CHECKPOINTS", tmp_path / "default")
    db = PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai", id="main")
    shared = DockerSandbox("agno-sandbox:claude", network="isolated", checkpoints=FileCheckpointStore(tmp_path))
    first = ClaudeAgent(id="first", db=db, sandbox=shared)
    second = ClaudeAgent(id="second", db=db, sandbox=shared)
    assert _harness.coordinator(first) is _harness.coordinator(second)
    other_db = ClaudeAgent(
        id="third", db=PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/other", id="other"), sandbox=shared
    )
    assert _harness.coordinator(other_db) is not _harness.coordinator(first)
    # A stored config with table-name overrides is rebuilt onto a db clone per load: the clones share
    # one coordinator, which is not the base db's, and each clone's session delete can reach it.
    overrides = {**db.to_dict(), "session_table": "coder_sessions"}
    registry = Registry(dbs=[db])
    clones = [resolve_db_from_config(overrides, registry=registry) for _ in range(2)]
    assert clones[0] is not clones[1] and clones[0] is not db
    on_clones = [_harness.coordinator(ClaudeAgent(id="fifth", db=clone, sandbox=shared)) for clone in clones]
    assert on_clones[0] is on_clones[1] and on_clones[0] is not _harness.coordinator(first)
    assert all(clone.sandbox_coordinators == [on_clones[0]] for clone in clones)
    # Engine-only dbs serialize no connection: the key takes it from the engine, so same-id dbs on
    # different servers stay apart while two engines on one server share.
    from sqlalchemy import create_engine

    engine_only = [
        _harness.coordinator(
            ClaudeAgent(id="sixth", db=PostgresDb(db_engine=create_engine(url), id="main"), sandbox=shared)
        )
        for url in (
            "postgresql+psycopg://ai:ai@localhost:1/one",
            "postgresql+psycopg://ai:ai@localhost:1/two",
            "postgresql+psycopg://ai:ai@localhost:1/one",
        )
    ]
    assert engine_only[0] is not engine_only[1] and engine_only[0] is engine_only[2]
    # The async adapter does not serialize its bindings table; a different table is a different store.
    from agno.db.postgres import AsyncPostgresDb

    async_url = "postgresql+psycopg://ai:ai@localhost:1/ai"
    by_bindings = [
        _harness.coordinator(
            ClaudeAgent(
                id="seventh", db=AsyncPostgresDb(db_url=async_url, id="main", sandbox_table=table), sandbox=shared
            )
        )
        for table in ("bindings_a", "bindings_b", "bindings_a")
    ]
    assert by_bindings[0] is not by_bindings[1] and by_bindings[0] is by_bindings[2]
    unset = ClaudeAgent(id="fourth", db=db, sandbox=DockerSandbox("agno-sandbox:claude", network="isolated"))
    assert _harness.coordinator(unset).transfer.store.root == tmp_path / "default"


class Answer(BaseModel):
    answer: str


@pytest.mark.asyncio
async def test_structured_output_is_parsed_into_the_callers_model(coordinator, sandbox):
    agent = ClaudeAgent(id="coder", output_schema=Answer, sandbox=sandbox)
    result = await agent.arun("hello", session_id="s1")
    assert result.content == Answer(answer="done")
    streamed = [event async for event in agent.arun("hello", session_id="s1", stream=True, yield_run_output=True)]
    assert streamed[-1].content == Answer(answer="done")


@pytest.mark.parametrize("value", ["read-only", object()])
def test_sandbox_must_be_a_sandbox(value):
    with pytest.raises(TypeError, match="sandbox= takes a Sandbox"):
        ClaudeAgent(sandbox=value)


@pytest.mark.asyncio
async def test_host_only_setting_assigned_after_construction_is_rejected(coordinator, sandbox):
    agent = CodexAgent(id="coder", sandbox=sandbox)
    agent.codex_bin = "/usr/local/bin/codex"
    with pytest.raises(ValueError, match="Not supported with sandbox=: codex_bin"):
        await agent.arun("hello", session_id="s1")
    assert not coordinator.calls


@pytest.mark.parametrize(
    "build, field",
    [
        (lambda sandbox: CodexAgent(turn_options={"cwd": "/repo"}, sandbox=sandbox), "turn_options"),
        (lambda sandbox: CodexAgent(thread_options={"cwd": "/repo"}, sandbox=sandbox), "thread_options"),
        (lambda sandbox: ClaudeAgent(plugins=[{"type": "local", "path": "/plugins/x"}], sandbox=sandbox), "plugins"),
    ],
)
def test_nested_host_paths_are_rejected(sandbox, build, field):
    with pytest.raises(ValueError, match="Not supported with sandbox=: " + field):
        build(sandbox)


def test_runtime_refuses_a_host_codex_binary():
    from agno.sandbox.protocol import validate_request

    with pytest.raises(ValueError, match="Runtime owns"):
        validate_request(
            dict(
                version=1,
                execution_id="e",
                run_id="r",
                agent_id="a",
                session_id="s",
                sdk="codex",
                input="hello",
                config={"codex_bin": "/usr/local/bin/codex"},
            )
        )


@pytest.mark.asyncio
async def test_cancellation_registration_is_cleaned_up(coordinator, sandbox, monkeypatch):
    import agno.run.cancel as cancel

    cleaned = []
    original = cancel.acleanup_run

    async def record(run_id):
        cleaned.append(run_id)
        await original(run_id)

    monkeypatch.setattr(cancel, "acleanup_run", record)
    agent = ClaudeAgent(id="coder", sandbox=sandbox)
    await agent.arun("hello", session_id="s1", run_id="direct")
    stream = agent.arun("hello", session_id="s1", run_id="streamed", stream=True)
    async for _ in stream:
        break
    await stream.aclose()
    assert cleaned == ["direct", "streamed"]


@pytest.mark.parametrize("operation", ["login_api_key", "alogin_api_key", "compact", "acompact"])
@pytest.mark.asyncio
async def test_codex_host_operations_refuse_a_sandboxed_agent(sandbox, operation):
    agent = CodexAgent(id="coder", sandbox=sandbox)
    method = getattr(agent, operation)
    with pytest.raises(ValueError, match="acts on this host, not the sandbox"):
        result = method("key") if "login" in operation else method("s1")
        if asyncio.iscoroutine(result):
            await result


@pytest.mark.asyncio
async def test_direct_run_carries_the_agent_name(coordinator, sandbox):
    agent = ClaudeAgent(id="coder", name="Coder", sandbox=sandbox)
    await agent.arun("hello", session_id="s1")
    _, execution = coordinator.calls[0]
    assert execution["agent_name"] == "Coder"


PNG = b"\x89PNG\r\n\x1a\nimage"


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_images_and_files_reach_the_coordinator(coordinator, sandbox, stream):
    from agno.media import File, Image

    agent = ClaudeAgent(id="coder", sandbox=sandbox)
    media = dict(images=[Image(content=PNG)], files=[File(content=b"notes", filename="notes.txt")])
    if stream:
        [event async for event in agent.arun("look", session_id="s1", stream=True, **media)]
    else:
        await agent.arun("look", session_id="s1", **media)
    _, execution = coordinator.calls[0]
    assert [image.content for image in execution["images"]] == [PNG]
    assert [(file.filename, file.content) for file in execution["files"]] == [("notes.txt", b"notes")]


@pytest.mark.asyncio
async def test_queued_options_carry_attachments_that_rebuild_identically(coordinator, sandbox):
    import json

    from agno.media import File, Image
    from agno.sandbox.media import encode_media

    agent = CodexAgent(id="coder", sandbox=sandbox)
    images, files = [Image(content=PNG)], [File(content=b"notes", filename="notes.txt")]
    options = _harness.submission(agent, "look", {"media": {"images": images, "files": files}})
    # The durable queue stores these options as JSON and the worker passes them back to arun.
    await agent.arun("look", session_id="s1", **json.loads(json.dumps(options)))
    _, execution = coordinator.calls[0]
    assert encode_media(images=execution["images"], files=execution["files"]) == encode_media(
        images=images, files=files
    )


@pytest.mark.asyncio
async def test_audio_and_oversized_attachments_are_rejected_before_the_coordinator(coordinator, sandbox):
    from agno.exceptions import UnsupportedMediaError
    from agno.media import Audio, File

    agent = ClaudeAgent(id="coder", sandbox=sandbox)
    with pytest.raises(UnsupportedMediaError):
        await agent.arun("listen", session_id="s1", audio=[Audio(content=b"wav", format="wav")])
    with pytest.raises(ValueError, match="512 KiB"):
        await agent.arun("read", session_id="s1", files=[File(content=b"x" * (512 * 1024 + 1), filename="big.txt")])
    with pytest.raises(ValueError, match="base64"):
        await agent.arun("read", session_id="s1", media=[{"kind": "file", "content": "!!", "name": "a.txt"}])
    assert coordinator.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("cls", [ClaudeAgent, CodexAgent])
@pytest.mark.parametrize("sync", [False, True])
async def test_repository_metadata_crosses_harness_and_queue_options(coordinator, sandbox, cls, sync):
    from agno.sandbox import Repository

    agent = cls(sandbox=sandbox, repository=Repository("https://github.com/example/application", branch="main"))
    metadata = {"repository": {"commit": "a" * 40}, "trace": "keep"}
    options = _harness.submission(agent, "inspect", {"metadata": metadata})
    assert options == {"metadata": metadata}
    if sync:
        result = agent.run("inspect", **options)
    else:
        result = await agent.arun("inspect", **options)
    assert result.status == RunStatus.completed
    execution = coordinator.calls[-1][1]
    assert execution["metadata"] == metadata
    assert execution["config"]["repository"]["branch"] == "main"


def test_agentos_applies_the_sandbox_startup_checks_to_team_members(tmp_path):
    """A sandboxed agent inside a served team, at any depth, is checked at startup like a served one."""
    from agno.db.postgres import PostgresDb
    from agno.job_queue import QueueConfig
    from agno.os import AgentOS
    from agno.sandbox.checkpoint import FileCheckpointStore
    from agno.team import Team

    def team_with(member, nested: bool = False):
        inner = Team(id="inner", name="Inner", members=[member])
        return Team(id="outer", name="Outer", members=[inner] if nested else [member])

    with pytest.raises(ValueError, match="PostgresDb"):
        AgentOS(
            teams=[team_with(ClaudeAgent(id="coder", sandbox=DockerSandbox("agno-sandbox:claude")))], telemetry=False
        )

    db = PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai")
    unset = ClaudeAgent(id="coder", sandbox=DockerSandbox("agno-sandbox:claude", network="isolated"))
    with pytest.raises(ValueError, match="checkpoints="):
        AgentOS(teams=[team_with(unset, nested=True)], db=db, queue=QueueConfig(durable=True), telemetry=False)

    named = DockerSandbox("agno-sandbox:claude", network="isolated", checkpoints=FileCheckpointStore(tmp_path))
    member = ClaudeAgent(id="coder", sandbox=named)
    AgentOS(teams=[team_with(member, nested=True)], db=db, queue=QueueConfig(durable=True), telemetry=False)
    assert member.db is db, "a sandboxed member without its own database coordinates on the OS database"


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [True, False])
async def test_workflow_reviewers_and_implementer_reuse_independent_sessions(coordinator, stream):
    import json

    from agno.workflow import Parallel, Step, Workflow

    sandbox = FakeSandbox(env={"GH_TOKEN": "inherited-write", "GITHUB_TOKEN": "fallback", "KEEP": "ok"})
    claude = ClaudeAgent(id="claude-1", sandbox=sandbox)
    codex = CodexAgent(id="codex-1", sandbox=sandbox)
    review = SandboxEnv("review", lambda: {"GH_TOKEN": "review-secret", "GITHUB_TOKEN": None})
    write = SandboxEnv("implement", lambda: {"GH_TOKEN": "implement-secret", "GITHUB_TOKEN": None})
    steps = []
    for number in range(3):
        steps.append(
            Parallel(
                Step(name=f"Claude review {number}", agent=claude, sandbox_env=review),
                Step(name=f"Codex review {number}", agent=codex, sandbox_env=review),
            )
        )
        steps.append(Step(name=f"Implement {number}", agent=claude, sandbox_env=write))
    workflow = Workflow(id="pr", name="PR", steps=steps)
    copy = workflow.deep_copy()
    assert copy.steps[1].sandbox_env is write and copy.steps[1].agent is claude
    if stream:
        events = [event async for event in copy.arun("review", session_id="pr1", stream=True)]
        assert "review-secret" not in str(events) and "implement-secret" not in str(events)
    else:
        output = await copy.arun("review", session_id="pr1")
        assert output.status == RunStatus.completed
        assert "implement-secret" not in str(output.to_dict())
    assert len(coordinator.calls) == 9
    sessions = {}
    for session, execution in coordinator.calls:
        environment = execution["env"]
        assert "GITHUB_TOKEN" not in environment and environment["KEEP"] == "ok"
        role = execution["agent_id"], environment["GH_TOKEN"]
        assert sessions.setdefault(role, session) == session
        assert environment["GH_TOKEN"] not in json.dumps(execution["config"])
        assert environment["GH_TOKEN"] not in execution["input"]
    assert set(sessions) == {
        ("claude-1", "review-secret"),
        ("codex-1", "review-secret"),
        ("claude-1", "implement-secret"),
    }
    assert len(set(sessions.values())) == 3
    assert sandbox.env == {"GH_TOKEN": "inherited-write", "GITHUB_TOKEN": "fallback", "KEEP": "ok"}


@pytest.mark.asyncio
async def test_same_agent_concurrent_scoped_and_default_runs(coordinator, monkeypatch):
    from agno.workflow import Parallel, Step

    agent = ClaudeAgent(id="coder", sandbox=FakeSandbox(env={"GH_TOKEN": "default-secret"}))
    reader = SandboxEnv("read", lambda: {"GH_TOKEN": "read-secret"})
    writer = SandboxEnv("write", lambda: {"GH_TOKEN": "write-secret"})
    Parallel(Step(agent=agent, sandbox_env=reader), Step(agent=agent, sandbox_env=writer))
    with pytest.raises(ValueError, match="coder"):
        Parallel(Step(agent=agent, sandbox_env=reader), Step(agent=agent, sandbox_env=reader))

    entered = asyncio.Event()
    original = coordinator.arun

    async def overlap(session_id, **execution):
        result = await original(session_id, **execution)
        if len(coordinator.calls) == 3:
            entered.set()
        await asyncio.wait_for(entered.wait(), 3)
        return result

    monkeypatch.setattr(coordinator, "arun", overlap)
    await asyncio.gather(
        agent.arun("review", session_id="r", sandbox_env=reader),
        agent.arun("fix", session_id="w", sandbox_env=writer),
        agent.arun("default", session_id="d"),
    )
    assert {sid: args["env"]["GH_TOKEN"] for sid, args in coordinator.calls} == {
        "r": "read-secret",
        "w": "write-secret",
        "d": "default-secret",
    }


def test_sandbox_env_is_python_only_and_cannot_disappear_on_load(coordinator, sandbox, tmp_path):
    import json

    from agno.exceptions import ComponentRehydrationError
    from agno.workflow import Step, Workflow

    agent = ClaudeAgent(id="coder", sandbox=sandbox)
    provider = MagicMock(return_value={"GH_TOKEN": "never-serialize"})
    env = SandboxEnv("reader", provider)
    step = Step(agent=agent, sandbox_env=env)
    data = step.to_dict()
    assert data["requires_sandbox_env"] is True
    assert "never-serialize" not in json.dumps(Workflow(name="PR", steps=[step]).to_dict()) + repr(step)
    provider.assert_not_called()
    from agno.workflow.step import UnresolvableCallableError

    placeholder = Step.from_dict(data)
    assert placeholder.to_dict() == data
    with pytest.raises(UnresolvableCallableError):
        placeholder.executor(None)
    with pytest.raises(ComponentRehydrationError):
        Step.from_dict(placeholder.to_dict(), strict=True)

    from agno.db.sqlite import SqliteDb
    from agno.workflow.workflow import get_workflows

    sandbox.id = "sandbox"
    db = SqliteDb(db_file=str(tmp_path / "listing.db"))
    Workflow(id="scoped", name="Scoped", steps=[step]).save(db=db)
    listed = get_workflows(db)
    assert [workflow.id for workflow in listed] == ["scoped"]
    assert listed[0].to_dict()["steps"][0] == data
    raw = {"GH_TOKEN": "untrusted"}
    with pytest.raises(ComponentRehydrationError):
        Step.from_dict({"agent_id": "coder", "sandbox_env": raw})
    with pytest.raises(ValueError, match="sandbox_env"):
        Step(agent=agent, sandbox_env=raw)
    with pytest.raises(ValueError, match="sandbox_env"):
        agent.run("go", sandbox_env=raw)
    with pytest.raises(ValueError, match="sandbox_env"):
        agent.arun("go", sandbox_env=env, background=True)
    with pytest.raises(ValueError, match="sandbox_env"):
        _harness.submission(agent, "go", {"sandbox_env": raw})
    with pytest.raises(ValueError, match="sandbox_env"):
        Workflow(name="PR", steps=[step]).run("go", sandbox_env=raw)
    with pytest.raises(ValueError, match="sandbox_env"):
        ClaudeAgent().run("go", sandbox_env=env)
    provider.assert_not_called()
    assert not coordinator.calls


@pytest.mark.parametrize(
    "key",
    [
        "OPENAI_API_KEY",
        "CODEX_HOME",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "ANTHROPIC_AUTH_TOKEN",
        "AWS_SESSION_TOKEN",
        "AGNO_SANDBOX_RUNTIME_TOKEN",
        "HOME",
        "PATH",
        "GIT_ASKPASS",
        "BAD=NAME",
    ],
)
def test_protected_environment_cannot_be_set_or_removed(key):
    for value in ("hidden-secret", None):
        with pytest.raises(ValueError, match="protected") as error:
            SandboxEnv("read", lambda: {key: value})._resolve({})
        assert "hidden-secret" not in str(error.value)


def test_provider_errors_and_runtime_echoes_are_redacted(coordinator, sandbox):
    from agno.sandbox.environment import _redact

    agent = ClaudeAgent(id="claude", sandbox=sandbox)
    provider = MagicMock(side_effect=RuntimeError("sensitive-token"))
    with pytest.raises(ValueError, match="provider failed") as error:
        agent.run("review", sandbox_env=SandboxEnv("read", provider))
    assert "sensitive-token" not in str(error.value)
    assert not coordinator.calls
    env = SandboxEnv("read", lambda: {"CUSTOM_TOKEN": "sensitive-token"})
    agent.run("review", sandbox_env=env)
    resolved = coordinator.calls[0][1]["env"]
    assert "sensitive-token" not in repr(resolved)
    assert _redact("output sensitive-token", resolved.secrets) == "output [redacted]"


@pytest.fixture
def scoped_workflow(sandbox, tmp_path):
    from agno.db.sqlite import SqliteDb
    from agno.workflow import Step, Workflow
    from agno.workflow.types import HumanReview

    agent = ClaudeAgent(id="reviewer", sandbox=sandbox)
    scope = SandboxEnv("review", lambda: {"GH_TOKEN": "fixture-read-token"})
    return Workflow(
        id="wf",
        db=SqliteDb(db_file=str(tmp_path / "wf.db")),
        steps=[
            Step(name="Review", agent=agent, sandbox_env=scope, human_review=HumanReview(requires_confirmation=True))
        ],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("in_run", [False, True])
async def test_scoped_resume_rejects_feedback_before_updating_paused_history(scoped_workflow, use_async, in_run):
    wf = scoped_workflow
    paused = await wf.arun("review", session_id="parent") if use_async else wf.run("review", session_id="parent")
    assert paused.is_paused
    stored = wf.db.get_run(paused.run_id, deserialize=False)
    requirement = paused.active_step_requirements[0]
    requirement.reject(feedback="copied fixture-read-token")
    params = (
        {"run_response": paused}
        if in_run
        else {"run_id": paused.run_id, "session_id": "parent", "step_requirements": [requirement]}
    )
    with pytest.raises(ValueError, match="environment credential"):
        if use_async:
            await wf.acontinue_run(**params)
        else:
            wf.continue_run(**params)
    assert wf.db.get_run(paused.run_id, deserialize=False) == stored


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["metadata", "session_state", "file", "filename"])
async def test_scoped_workflow_checks_defaults_and_file_bytes_before_creating_session(
    scoped_workflow, tmp_path, source
):
    from agno.db.base import SessionType
    from agno.media import File
    from agno.media.storage.local import LocalMediaStorage

    wf = scoped_workflow
    storage_dir = tmp_path / "media"
    wf.media_storage = LocalMediaStorage(base_path=str(storage_dir))
    wf.store_media = True
    kwargs = {}
    if source in ("file", "filename"):
        path = tmp_path / ("fixture-read-token.txt" if source == "filename" else "logs.txt")
        path.write_bytes(b"report" if source == "filename" else b"." * 65531 + b"fixture-read-token")
        kwargs["files"] = [File(filepath=path)]
    else:
        setattr(wf, source, {"nested": [{"fixture-read-token"}]})
    for session_id in ("async", "sync"):
        with pytest.raises(ValueError, match="environment credential"):
            if session_id == "async":
                await wf.arun("review", session_id=session_id, **kwargs)
            else:
                wf.run("review", session_id=session_id, **kwargs)
        assert wf.db.get_session(session_id=session_id, session_type=SessionType.WORKFLOW) is None
    assert not any(p.is_file() for p in storage_dir.rglob("*"))


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["sync", "async", "async_sync_storage"])
async def test_scoped_nested_media_is_checked_at_upload_and_safe_files_still_persist(scoped_workflow, tmp_path, mode):
    from agno.media import File
    from agno.media.storage.local import LocalMediaStorage
    from agno.run.workflow import WorkflowRunOutput
    from agno.workflow.types import StepOutput

    wf = scoped_workflow
    from agno.media.storage.local import AsyncLocalMediaStorage

    use_async = mode != "sync"
    directory = tmp_path / "objects"
    backend = AsyncLocalMediaStorage if mode == "async" else LocalMediaStorage
    wf.media_storage = backend(base_path=str(directory))
    wf.store_media = True
    path = tmp_path / "diagnostics.txt"
    run = WorkflowRunOutput(
        run_id="run",
        session_id="parent",
        step_results=[StepOutput(step_name="diagnostics", files=[File(filepath=path)])],
    )
    path.write_bytes(b"fixture-read-token")
    with pytest.raises(ValueError, match="environment credential"):
        if use_async:
            await wf.asave_run(run, "parent")
        else:
            wf.save_run(run, "parent")
    assert not any(p.is_file() for p in directory.rglob("*"))
    path.write_bytes(b"safe report")
    if use_async:
        await wf.asave_run(run, "parent")
    else:
        wf.save_run(run, "parent")
    assert any(p.is_file() and p.read_bytes() == b"safe report" for p in directory.rglob("*"))


def test_scoped_env_reports_short_flags_at_resolution():
    with pytest.raises(ValueError, match="short flags in sandbox.env"):
        SandboxEnv("read", lambda: {"GH_PROMPT_DISABLED": "1"})._resolve({})


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_scoped_workflow_rechecks_state_at_persistence(scoped_workflow, use_async):
    from agno.db.base import SessionType

    wf = scoped_workflow
    run = wf.run("review", session_id="parent")
    session = wf.db.get_session(session_id="parent", session_type=SessionType.WORKFLOW)
    saved = wf.db.get_run(run.run_id, deserialize=False)
    session.session_data["session_state"]["copied"] = "fixture-read-token"
    run.metadata = {"copied": "fixture-read-token"}
    with pytest.raises(ValueError, match="environment credential"):
        if use_async:
            await wf.asave_session(session)
        else:
            wf.save_session(session)
    with pytest.raises(ValueError, match="environment credential"):
        if use_async:
            await wf.asave_run(run, "parent")
        else:
            wf.save_run(run, "parent")
    assert wf.db.get_run(run.run_id, deserialize=False) == saved
    assert "fixture-read-token" not in str(
        wf.db.get_session(session_id="parent", session_type=SessionType.WORKFLOW).to_dict()
    )
