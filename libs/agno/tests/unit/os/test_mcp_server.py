"""Unit tests for the AgentOS MCP server.

Covers the three things added/fixed for the MCP server:
  1. Custom tools can be registered and called over the MCP server.
  2. The built-in tools can be disabled or scoped by tag, leaving only what you want.
  3. ``run_agent`` / ``run_team`` / ``run_workflow`` thread the caller's identity into ``arun``.

The FastMCP tool surface is exercised directly with an in-memory client, without the
HTTP/JWT transport layer (that path is covered by the system tests in tests/system).
"""

import pytest

pytest.importorskip("fastmcp")

import asyncio  # noqa: E402
import inspect  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402
from typing import Any, AsyncIterator, Iterator, Optional  # noqa: E402
from uuid import uuid4  # noqa: E402

import httpx  # noqa: E402
from fastmcp import Client, Context  # noqa: E402
from fastmcp.utilities.versions import VersionSpec  # noqa: E402
from starlette.middleware import Middleware  # noqa: E402
from starlette.middleware.base import BaseHTTPMiddleware  # noqa: E402

import agno.os.mcp as mcp_mod  # noqa: E402
from agno.agent import Agent  # noqa: E402
from agno.db.schemas.service_accounts import ServiceAccount  # noqa: E402
from agno.models.base import Model  # noqa: E402
from agno.models.message import MessageMetrics  # noqa: E402
from agno.models.response import ModelResponse  # noqa: E402
from agno.os import AgentOS, MCPConfig, MCPServerConfig  # noqa: E402
from agno.os.config import AuthorizationConfig  # noqa: E402
from agno.os.mcp import _resolve_user_id, build_mcp_server, get_mcp_server  # noqa: E402
from agno.os.middleware.jwt import AuthMiddleware  # noqa: E402
from agno.os.service_accounts import ServiceAccountVerification, VerificationStatus, generate_token  # noqa: E402
from agno.os.settings import AgnoAPISettings  # noqa: E402
from agno.run.agent import RunOutput  # noqa: E402
from agno.run.team import TeamRunOutput  # noqa: E402
from agno.run.workflow import WorkflowRunOutput  # noqa: E402
from agno.team.team import Team  # noqa: E402
from agno.tools import tool  # noqa: E402
from agno.workflow.step import Step  # noqa: E402
from agno.workflow.workflow import Workflow  # noqa: E402

# The full set of built-in tools, keyed by their tag group. The surface is deliberately
# 8 tools: an operator surface for LLM frontends, not a database console.
CORE_TOOLS = {"get_agentos_config", "run_agent", "run_team", "run_workflow", "continue_run", "cancel_run"}
SESSION_TOOLS = {"get_sessions", "get_session_runs"}
ALL_BUILTIN_TOOLS = CORE_TOOLS | SESSION_TOOLS


def _agent() -> Agent:
    return Agent(id="demo-agent", name="Demo Agent")


def _bind_ownership(component, component_id, session_id, run_id):
    """Feed the run-ownership gate a matching agent session so it passes for real (the
    gate logic still runs; rejection is covered in test_mcp_exposed_components.py)."""
    from agno.run.agent import RunOutput
    from agno.session.agent import AgentSession

    sess = AgentSession(
        session_id=session_id,
        agent_id=component_id,
        runs=[RunOutput(run_id=run_id, agent_id=component_id, session_id=session_id)],
    )

    async def _fake_aget_session(session_id=None, user_id=None, **kw):
        return sess

    component.aget_session = _fake_aget_session


async def _tool_names(os: AgentOS) -> set:
    async with Client(build_mcp_server(os)) as client:
        return {t.name for t in await client.list_tools()}


async def _call_tool(os: AgentOS, name: str, args: dict):
    async with Client(build_mcp_server(os)) as client:
        return await client.call_tool(name, args)


def _stub_arun(component, run_output):
    """Replace ``component.arun`` with a streaming stub that records the identity kwargs.

    The run tools consume ``arun`` as a stream (``stream=True, yield_run_output=True``),
    so the stub is an async generator whose last item is the final run output.
    """
    captured: dict = {}

    async def fake_arun(message, **kwargs):
        captured["message"] = message
        captured["user_id"] = kwargs.get("user_id")
        captured["session_id"] = kwargs.get("session_id")
        # Agent/team tools must request the final output explicitly; workflows have no
        # yield_run_output kwarg (the consumer accepts a bare WorkflowRunOutput instead).
        # Gating on this catches a regression where the tools stop passing it.
        if kwargs.get("yield_run_output") or isinstance(run_output, WorkflowRunOutput):
            yield run_output

    component.arun = fake_arun  # type: ignore[method-assign]
    return captured


@pytest.fixture(autouse=True)
def _resolve_by_identity(monkeypatch):
    """Resolve run tools to the in-memory (stubbed) component instance.

    Production ``_resolve_run_component`` deep-copies (create_fresh) and consults the DB
    registry, which would discard the ``.arun`` stub these tests set on the instance. The
    real resolution behaviour (create_fresh isolation, db/registry, factories) is covered
    by test_mcp_resolution.py.
    """

    async def _resolve(os, kind, component_id, *, user_id, session_id, strict=True, version=None, published_only=True):
        pool = {"agents": os.agents, "teams": os.teams, "workflows": os.workflows}.get(kind) or []
        for component in pool:
            if getattr(component, "id", None) == component_id:
                return component
        singular = {"agents": "Agent", "teams": "Team", "workflows": "Workflow"}[kind]
        raise Exception(f"{singular} {component_id} not found")

    monkeypatch.setattr(mcp_mod, "_resolve_run_component", _resolve)


# ==================== Custom tools ====================


async def test_custom_plain_callable_is_registered_and_callable():
    """A plain function is registered as an MCP tool and is callable over the server."""

    def reverse_text(text: str) -> str:
        """Reverse the given text."""
        return text[::-1]

    os = AgentOS(agents=[_agent()], mcp_server=MCPServerConfig(default_tools=True, tools=[reverse_text]))

    assert "reverse_text" in await _tool_names(os)
    result = await _call_tool(os, "reverse_text", {"text": "abc"})
    assert result.data == "cba"


async def test_custom_agno_tool_is_registered_with_its_name():
    """An Agno @tool callable is registered using its declared name/description and is callable."""

    @tool(name="lookup_widget", description="Look up a widget by id")
    def lookup_widget(widget_id: str) -> str:
        """Return a widget summary."""
        return f"widget:{widget_id}"

    os = AgentOS(
        agents=[_agent()],
        mcp_server=MCPServerConfig(tools=[lookup_widget], enable_builtin_tools=False),
    )

    assert await _tool_names(os) == {"lookup_widget"}
    result = await _call_tool(os, "lookup_widget", {"widget_id": "42"})
    assert result.data == "widget:42"


async def test_unregisterable_custom_tool_raises():
    """A non-callable custom tool fails loudly rather than being silently dropped."""
    with pytest.raises(TypeError):
        build_mcp_server(AgentOS(agents=[_agent()], mcp_server=MCPServerConfig(default_tools=True, tools=[object()])))


# ==================== Scoping the built-ins ====================


async def test_default_registers_all_builtin_tools():
    """With plain mcp_server=True, every built-in tool is registered (unchanged behavior)."""
    os = AgentOS(agents=[_agent()], mcp_server=True)
    assert await _tool_names(os) == ALL_BUILTIN_TOOLS


@pytest.mark.parametrize("config", [True, MCPConfig(default_tools=True), MCPConfig(enable_builtin_tools=True)])
async def test_default_tools_are_explicit_with_config(config):
    os = AgentOS(agents=[_agent()], mcp=config)
    assert await _tool_names(os) == ALL_BUILTIN_TOOLS


@pytest.mark.parametrize("config_class", [MCPConfig, MCPServerConfig])
async def test_custom_config_defaults_to_only_its_tools(config_class):
    config = config_class(tools=[_noop_tool])
    assert config.default_tools is False
    os = AgentOS(agents=[_agent()], mcp=config)
    assert await _tool_names(os) == {"_noop_tool"}
    assert (await _call_tool(os, "_noop_tool", {})).data == "ok"


@pytest.mark.parametrize("options", [{}, {"name": "Support"}, {"stateless": True}, {"include_tags": {"core"}}])
def test_config_without_a_tool_surface_has_migration_guidance(options):
    with pytest.raises(ValueError) as exc:
        MCPConfig(**options)
    message = str(exc.value)
    assert "MCPConfig(tools=[...])" in message
    assert "MCPConfig(default_tools=True)" in message
    assert "AgentOS(mcp=True)" in message


async def test_include_tags_does_not_enable_default_tools():
    os = AgentOS(agents=[_agent()], mcp=MCPConfig(tools=[_noop_tool], include_tags={"core"}))
    assert await _tool_names(os) == {"_noop_tool"}


@pytest.mark.parametrize(
    "kwargs, reported",
    [
        pytest.param({"include_tags": {"session"}}, ["session"], id="session"),
        # Advice must name a path that works: lifecycle_tools=True adds the pair only
        # alongside an exposed component, so a callable-only surface needs default_tools.
        pytest.param({"include_tags": {"lifecycle"}}, ["lifecycle"], id="lifecycle-callable-only"),
        pytest.param(
            {"include_tags": {"lifecycle"}, "lifecycle_tools": True},
            ["lifecycle"],
            id="lifecycle-without-exposure",
        ),
        pytest.param({"include_tags": {"core", "session"}}, ["core", "session"], id="several-tags"),
    ],
)
def test_include_tags_without_default_tools_warns(monkeypatch, kwargs, reported):
    warnings: list = []
    monkeypatch.setattr("agno.utils.log.log_warning", lambda msg, *a, **kw: warnings.append(msg))

    MCPConfig(tools=[_noop_tool], **kwargs)

    assert len(warnings) == 1
    assert "include_tags has no effect" in warnings[0]
    assert "default_tools=True" in warnings[0]
    assert str(reported) in warnings[0]


def test_include_tags_lifecycle_is_quiet_when_the_ride_along_serves_it(monkeypatch):
    """An exposed component plus lifecycle_tools=True registers the pair, so nothing is missing."""
    warnings: list = []
    monkeypatch.setattr("agno.utils.log.log_warning", lambda msg, *a, **kw: warnings.append(msg))

    MCPConfig(tools=[_agent().as_tool(name="ask")], lifecycle_tools=True, include_tags={"lifecycle"})

    assert warnings == []


def test_include_tags_reports_only_the_tags_the_ride_along_cannot_serve(monkeypatch):
    """The ride-along covers ``lifecycle``; ``session`` still needs default_tools=True."""
    warnings: list = []
    monkeypatch.setattr("agno.utils.log.log_warning", lambda msg, *a, **kw: warnings.append(msg))

    MCPConfig(
        tools=[_agent().as_tool(name="ask")],
        lifecycle_tools=True,
        include_tags={"lifecycle", "session"},
    )

    assert len(warnings) == 1
    assert "['session']" in warnings[0]


@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({"include_tags": set()}, id="empty-include-tags"),
        pytest.param({"exclude_tags": {"lifecycle"}, "lifecycle_tools": True}, id="exclude-only"),
        pytest.param({"default_tools": True, "include_tags": {"session"}}, id="default-tools-on"),
    ],
)
def test_include_tags_warning_skips_effective_configs(monkeypatch, kwargs):
    warnings: list = []
    monkeypatch.setattr("agno.utils.log.log_warning", lambda msg, *a, **kw: warnings.append(msg))

    MCPConfig(tools=[_noop_tool], **kwargs)

    assert warnings == []


async def test_disabling_builtins_yields_only_custom_tools():
    """enable_builtin_tools=False ships ONLY the custom tools (the @context 'one tool' shape)."""

    def ping() -> str:
        """Return pong."""
        return "pong"

    os = AgentOS(
        agents=[_agent()],
        mcp_server=MCPServerConfig(tools=[ping], enable_builtin_tools=False),
    )
    assert await _tool_names(os) == {"ping"}


def test_disabling_builtins_with_no_custom_tools_is_rejected_at_construction():
    """A config that would mount /mcp with zero tools fails fast with an actionable error.

    Almost always a typo (user disabled built-ins meaning to ship their own and forgot
    ``tools=[...]``); we'd rather surface that at config-construction than boot a server
    that happily lists no tools.
    """
    with pytest.raises(ValueError, match="zero tools"):
        MCPServerConfig(enable_builtin_tools=False)


def _noop_tool() -> str:
    """Return ok."""
    return "ok"


@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({"include_tags": set()}, id="empty-include-tags"),
        # The pre-lifecycle spelling must keep meaning "no tools": ``lifecycle`` never
        # enters the enabled set implicitly, so a config written before the tag existed
        # does not silently regain the run-resumption pair on upgrade.
        pytest.param({"exclude_tags": {"core", "session"}}, id="exclude-every-original-tag"),
        pytest.param({"exclude_tags": {"core", "session", "lifecycle"}}, id="exclude-every-tag"),
        pytest.param({"include_tags": {"core"}, "exclude_tags": {"core"}}, id="exclude-cancels-include"),
    ],
)
def test_tag_scoping_to_zero_builtins_without_custom_tools_warns(monkeypatch, kwargs):
    """The tags reach the same zero-tool server the check above rejects.

    ``enable_builtin_tools`` is still True in each of these, so the ``zero tools`` branch
    never fires and the config is accepted -- then ``/mcp`` lists nothing. Warned rather
    than raised because, unlike ``enable_builtin_tools=False``, this shape is accepted
    today and callers may be relying on it.
    """
    warnings: list = []
    monkeypatch.setattr("agno.utils.log.log_warning", lambda msg, *a, **kw: warnings.append(msg))

    MCPServerConfig(default_tools=True, **kwargs)

    assert len(warnings) == 1
    assert "resolves to zero tools" in warnings[0]


@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({"default_tools": True}, id="defaults"),
        pytest.param({"default_tools": True, "include_tags": {"core"}}, id="scoped-to-core"),
        pytest.param({"default_tools": True, "exclude_tags": {"session"}}, id="drops-session"),
        pytest.param({"include_tags": set(), "tools": [_noop_tool]}, id="no-builtins-but-custom-tools"),
        pytest.param({"tools": [_noop_tool], "enable_builtin_tools": False}, id="custom-tools-only"),
    ],
)
def test_configs_that_still_register_a_tool_do_not_warn(monkeypatch, kwargs):
    """Anything that ends up with at least one tool stays silent -- no behavior change."""
    warnings: list = []
    monkeypatch.setattr("agno.utils.log.log_warning", lambda msg, *a, **kw: warnings.append(msg))

    MCPServerConfig(**kwargs)

    assert warnings == []


async def test_zero_tool_tag_scoping_still_builds_an_empty_server(monkeypatch):
    """The warning is advisory: the resolved surface is unchanged (still empty)."""
    monkeypatch.setattr("agno.utils.log.log_warning", lambda msg, *a, **kw: None)

    # The pre-lifecycle spelling: excluding the two original tags must still resolve to
    # an empty server on upgrade (the dual-tagged pair must not ride back via an
    # implicitly enabled ``lifecycle``).
    os = AgentOS(agents=[_agent()], mcp_server=MCPServerConfig(default_tools=True, exclude_tags={"core", "session"}))
    assert await _tool_names(os) == set()


async def test_include_tags_scopes_builtins_to_core():
    os = AgentOS(agents=[_agent()], mcp_server=MCPServerConfig(default_tools=True, include_tags={"core"}))
    assert await _tool_names(os) == CORE_TOOLS


async def test_exclude_tags_drops_session_builtins():
    os = AgentOS(agents=[_agent()], mcp_server=MCPServerConfig(default_tools=True, exclude_tags={"session"}))
    names = await _tool_names(os)
    assert names == CORE_TOOLS
    assert not (names & SESSION_TOOLS)


async def test_exclude_core_removes_the_lifecycle_pair():
    """continue_run/cancel_run are core tools: excluding ``core`` removes them exactly
    as it did before the ``lifecycle`` tag existed. A read-only surface built with
    ``exclude_tags={"core"}`` must not silently retain run mutation."""
    os = AgentOS(agents=[_agent()], mcp=MCPConfig(default_tools=True, exclude_tags={"core"}))
    assert await _tool_names(os) == SESSION_TOOLS


async def test_exclude_lifecycle_keeps_the_default_surface_intact():
    """``lifecycle`` gates only the exposure ride-along: excluding it with the default
    surface on leaves the pair in place (they are core tools there)."""
    os = AgentOS(agents=[_agent()], mcp=MCPConfig(default_tools=True, exclude_tags={"lifecycle"}))
    assert await _tool_names(os) == CORE_TOOLS | SESSION_TOOLS


async def test_lifecycle_tools_flag_leaves_the_default_surface_alone():
    """``lifecycle_tools=False`` turns off the exposure ride-along, not the pair's core
    membership -- with no exposures configured the default surface is unchanged."""
    os = AgentOS(agents=[_agent()], mcp=MCPConfig(default_tools=True, lifecycle_tools=False))
    assert await _tool_names(os) == CORE_TOOLS | SESSION_TOOLS


async def test_include_lifecycle_alone_serves_only_the_pair():
    """The tag is explicitly includable: a surface of just the run-resumption pair."""
    os = AgentOS(agents=[_agent()], mcp=MCPConfig(default_tools=True, include_tags={"lifecycle"}))
    assert await _tool_names(os) == {"continue_run", "cancel_run"}


def test_unknown_include_tag_is_rejected():
    """A typo like ``{"sessions"}`` (plural) would silently produce an empty server. The
    ``MCPBuiltinTag`` Literal makes pydantic reject it at construction."""
    with pytest.raises(ValueError, match="Input should be 'core', 'session' or 'lifecycle'"):
        MCPServerConfig(default_tools=True, include_tags={"sessions"})


def test_removed_memory_tag_is_rejected():
    """The memory tools were removed from the MCP surface; the old tag must fail loudly
    instead of silently scoping nothing."""
    with pytest.raises(ValueError, match="Input should be 'core', 'session' or 'lifecycle'"):
        MCPServerConfig(default_tools=True, exclude_tags={"memory"})


def test_known_tags_are_accepted():
    """Sanity: the typed fields don't fight the documented values."""
    MCPServerConfig(default_tools=True, include_tags={"core", "session"})
    MCPServerConfig(default_tools=True, exclude_tags={"core"})


async def test_custom_tools_coexist_with_scoped_builtins():
    """Custom tools register alongside a scoped subset of the built-ins."""

    def ping() -> str:
        """Return pong."""
        return "pong"

    os = AgentOS(
        agents=[_agent()],
        mcp_server=MCPServerConfig(default_tools=True, tools=[ping], include_tags={"core"}),
    )
    assert await _tool_names(os) == CORE_TOOLS | {"ping"}


# ==================== Identity threading ====================


def test_resolve_user_id_binds_to_jwt_subject(monkeypatch):
    """_resolve_user_id returns the caller arg with no request, and the JWT subject with one."""
    import fastmcp.server.dependencies as deps

    class _State:
        user_id = "jwt-subject-1"

    class _Req:
        state = _State()

    # No HTTP request in flight -> the caller-provided value is returned unchanged.
    assert _resolve_user_id("caller") == "caller"
    assert _resolve_user_id(None) is None

    # An authenticated request -> the JWT subject wins over whatever the caller passed.
    monkeypatch.setattr(deps, "get_http_request", lambda: _Req())
    assert _resolve_user_id(None) == "jwt-subject-1"
    assert _resolve_user_id("caller") == "jwt-subject-1"


async def test_run_agent_threads_resolved_identity(monkeypatch):
    """run_agent passes the resolved user_id (and the caller's session_id) into agent.arun."""
    monkeypatch.setattr(mcp_mod, "_resolve_user_id", lambda caller: "jwt-alice")

    agent = _agent()
    captured = _stub_arun(agent, RunOutput(content="ok"))
    os = AgentOS(agents=[agent], mcp_server=True)

    await _call_tool(os, "run_agent", {"agent_id": agent.id, "message": "hi", "session_id": "s-1"})

    assert captured["message"] == "hi"
    assert captured["user_id"] == "jwt-alice"
    assert captured["session_id"] == "s-1"


async def test_run_team_threads_resolved_identity(monkeypatch):
    monkeypatch.setattr(mcp_mod, "_resolve_user_id", lambda caller: "jwt-alice")

    team = Team(id="demo-team", name="Demo Team", members=[_agent()])
    captured = _stub_arun(team, TeamRunOutput(content="ok"))
    os = AgentOS(teams=[team], mcp_server=True)

    await _call_tool(os, "run_team", {"team_id": team.id, "message": "hi", "session_id": "s-2"})

    assert captured["user_id"] == "jwt-alice"
    assert captured["session_id"] == "s-2"


async def test_run_workflow_threads_resolved_identity(monkeypatch):
    monkeypatch.setattr(mcp_mod, "_resolve_user_id", lambda caller: "jwt-alice")

    workflow = Workflow(id="demo-wf", name="Demo WF", steps=[Step(agent=_agent())])
    captured = _stub_arun(workflow, WorkflowRunOutput(content="ok"))
    os = AgentOS(workflows=[workflow], mcp_server=True)

    await _call_tool(os, "run_workflow", {"workflow_id": workflow.id, "message": "hi", "session_id": "s-3"})

    assert captured["user_id"] == "jwt-alice"
    assert captured["session_id"] == "s-3"


def test_detached_trace_context_starts_a_new_root_trace():
    """The MCP tracing fix: `_detached_trace_context` makes a span started inside it the
    ROOT of a new trace. FastMCP wraps every tool call in an identity-less `tools/call ...`
    span; without detaching, the agno run span nests under it and the trace layer (which
    reads a trace's identity from its root span) attributes the run to that protocol span,
    producing a NULL/mislabeled trace. Detaching makes the run its own root, attributed like
    a REST run."""
    pytest.importorskip("opentelemetry")
    from opentelemetry import trace as otel_trace
    from opentelemetry.sdk.trace import TracerProvider

    tracer = TracerProvider().get_tracer("test")
    with tracer.start_as_current_span("tools/call run_agent") as protocol_span:
        protocol_ctx = protocol_span.get_span_context()
        assert protocol_ctx.is_valid

        with mcp_mod._detached_trace_context():
            # No current recording span inside the detach -> the run span cannot inherit
            # FastMCP's protocol span.
            assert not otel_trace.get_current_span().get_span_context().is_valid
            with tracer.start_as_current_span("Demo.arun") as run_span:
                assert run_span.parent is None, "run span must be a root, not nested"
                assert run_span.get_span_context().trace_id != protocol_ctx.trace_id

        # The FastMCP span is current again once the run completes.
        assert otel_trace.get_current_span().get_span_context().trace_id == protocol_ctx.trace_id


# ==================== Session minting (omitted session_id -> fresh session per call) ====================
#
# The run tools must mint a fresh session_id when the caller omits one, exactly like the
# REST run routes, rather than forwarding session_id=None and letting the component fall
# back to its sticky per-instance session. The autouse _resolve_by_identity fixture hands
# the run tools the SHARED instance -- the same resolution shape as an AgentProtocol /
# RemoteAgent / RemoteTeam / remote workflow, which get_agent_by_id returns without a
# per-call deep_copy -- so these tests exercise exactly the path where the bug (every
# "sessionless" call collapsing into one ever-growing conversation) manifested.


class _MockModel(Model):
    """Minimal offline model: returns a canned response with no network call, so the run
    tools can drive the real ``arun`` / ``initialize_session`` path in a unit test."""

    def __init__(self) -> None:
        super().__init__(id="test-model", name="test-model", provider="test")
        self.instructions = None
        self._r = ModelResponse(content="ok", role="assistant", response_usage=MessageMetrics())

    def get_instructions_for_model(self, *a: Any, **k: Any) -> Any:
        return None

    def get_system_message_for_model(self, *a: Any, **k: Any) -> Any:
        return None

    async def aget_instructions_for_model(self, *a: Any, **k: Any) -> Any:
        return None

    async def aget_system_message_for_model(self, *a: Any, **k: Any) -> Any:
        return None

    def parse_args(self, *a: Any, **k: Any) -> dict:
        return {}

    def invoke(self, *a: Any, **k: Any) -> ModelResponse:
        return self._r

    async def ainvoke(self, *a: Any, **k: Any) -> ModelResponse:
        return self._r

    def invoke_stream(self, *a: Any, **k: Any) -> Iterator[ModelResponse]:
        yield self._r

    async def ainvoke_stream(self, *a: Any, **k: Any) -> AsyncIterator[ModelResponse]:
        yield self._r
        return

    def _parse_provider_response(self, response: Any, **k: Any) -> ModelResponse:
        return self._r

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return self._r


def _capture_run_sessions(component, run_output) -> list:
    """Record the session_id the run tool hands ``arun`` on every call.

    Returns a list appended to per call, so distinctness across sequential and parallel
    calls can be asserted. Mirrors ``_stub_arun`` but keeps every call's session_id instead
    of only the last. Before the fix the tool forwarded ``session_id=None``; after it, a
    fresh uuid per call.
    """
    sessions: list = []

    async def fake_arun(message, **kwargs):
        sessions.append(kwargs.get("session_id"))
        if kwargs.get("yield_run_output") or isinstance(run_output, WorkflowRunOutput):
            yield run_output

    component.arun = fake_arun  # type: ignore[method-assign]
    return sessions


def _result_session_id(result) -> Optional[str]:
    structured = result.structured_content or {}
    return (structured.get("result", structured) or {}).get("session_id")


async def test_run_agent_mints_a_new_session_when_omitted():
    """Omitting session_id makes run_agent pass a fresh (non-None) session_id to arun."""
    agent = _agent()
    sessions = _capture_run_sessions(agent, RunOutput(content="ok"))
    os = AgentOS(agents=[agent], mcp_server=True)

    await _call_tool(os, "run_agent", {"agent_id": agent.id, "message": "hi"})

    assert len(sessions) == 1
    assert sessions[0] is not None and sessions[0] != ""


async def test_run_agent_omitted_session_is_distinct_per_call():
    """Two sessionless run_agent calls against the SAME instance get two distinct sessions
    -- the core regression: sessionless runs must not collapse into one shared conversation."""
    agent = _agent()
    sessions = _capture_run_sessions(agent, RunOutput(content="ok"))
    os = AgentOS(agents=[agent], mcp_server=True)

    async with Client(build_mcp_server(os)) as client:
        await client.call_tool("run_agent", {"agent_id": agent.id, "message": "one"})
        await client.call_tool("run_agent", {"agent_id": agent.id, "message": "two"})

    assert all(s for s in sessions)  # both non-empty
    assert sessions[0] != sessions[1]


async def test_run_agent_parallel_omitted_sessions_are_distinct():
    """Concurrent sessionless run_agent calls still mint distinct sessions (no shared default)."""
    agent = _agent()
    sessions = _capture_run_sessions(agent, RunOutput(content="ok"))
    os = AgentOS(agents=[agent], mcp_server=True)

    async with Client(build_mcp_server(os)) as client:
        await asyncio.gather(
            client.call_tool("run_agent", {"agent_id": agent.id, "message": "a"}),
            client.call_tool("run_agent", {"agent_id": agent.id, "message": "b"}),
        )

    assert len(sessions) == 2
    assert all(s for s in sessions)
    assert sessions[0] != sessions[1]


async def test_run_agent_explicit_session_is_reused():
    """An explicit session_id is honoured verbatim across calls -- continuity still works."""
    agent = _agent()
    sessions = _capture_run_sessions(agent, RunOutput(content="ok"))
    os = AgentOS(agents=[agent], mcp_server=True)

    async with Client(build_mcp_server(os)) as client:
        await client.call_tool("run_agent", {"agent_id": agent.id, "message": "one", "session_id": "fixed-1"})
        await client.call_tool("run_agent", {"agent_id": agent.id, "message": "two", "session_id": "fixed-1"})

    assert sessions == ["fixed-1", "fixed-1"]


async def test_run_team_omitted_session_is_distinct_per_call():
    """run_team applies the same fix: sessionless calls mint distinct sessions."""
    team = Team(id="demo-team", name="Demo Team", members=[_agent()])
    sessions = _capture_run_sessions(team, TeamRunOutput(content="ok"))
    os = AgentOS(teams=[team], mcp_server=True)

    async with Client(build_mcp_server(os)) as client:
        await client.call_tool("run_team", {"team_id": team.id, "message": "one"})
        await client.call_tool("run_team", {"team_id": team.id, "message": "two"})

    assert all(s for s in sessions)
    assert sessions[0] != sessions[1]


async def test_run_team_explicit_session_is_reused():
    team = Team(id="demo-team", name="Demo Team", members=[_agent()])
    sessions = _capture_run_sessions(team, TeamRunOutput(content="ok"))
    os = AgentOS(teams=[team], mcp_server=True)

    await _call_tool(os, "run_team", {"team_id": team.id, "message": "hi", "session_id": "team-sess"})

    assert sessions == ["team-sess"]


async def test_run_workflow_omitted_session_is_distinct_per_call():
    """run_workflow applies the same fix: sessionless calls mint distinct sessions."""
    workflow = Workflow(id="demo-wf", name="Demo WF", steps=[Step(agent=_agent())])
    sessions = _capture_run_sessions(workflow, WorkflowRunOutput(content="ok"))
    os = AgentOS(workflows=[workflow], mcp_server=True)

    async with Client(build_mcp_server(os)) as client:
        await client.call_tool("run_workflow", {"workflow_id": workflow.id, "message": "one"})
        await client.call_tool("run_workflow", {"workflow_id": workflow.id, "message": "two"})

    assert all(s for s in sessions)
    assert sessions[0] != sessions[1]


async def test_run_workflow_explicit_session_is_reused():
    workflow = Workflow(id="demo-wf", name="Demo WF", steps=[Step(agent=_agent())])
    sessions = _capture_run_sessions(workflow, WorkflowRunOutput(content="ok"))
    os = AgentOS(workflows=[workflow], mcp_server=True)

    await _call_tool(os, "run_workflow", {"workflow_id": workflow.id, "message": "hi", "session_id": "wf-sess"})

    assert sessions == ["wf-sess"]


async def test_run_agent_omitted_session_end_to_end_returns_distinct_ids(monkeypatch):
    """End-to-end reproduction: driving the REAL arun on a shared instance, two sessionless
    calls return two distinct session_ids in structuredContent, and nothing sticks to the
    instance (the tool always hands arun a concrete session, so the sticky branch never fires)."""
    monkeypatch.setattr(mcp_mod, "_resolve_user_id", lambda caller: None)
    agent = Agent(id="demo-agent", name="Demo Agent", model=_MockModel())
    os = AgentOS(agents=[agent], mcp_server=True)

    async with Client(build_mcp_server(os)) as client:
        r1 = await client.call_tool("run_agent", {"agent_id": agent.id, "message": "one"})
        r2 = await client.call_tool("run_agent", {"agent_id": agent.id, "message": "two"})

    s1, s2 = _result_session_id(r1), _result_session_id(r2)
    assert s1 and s2 and s1 != s2
    # No sticky session leaked onto the shared instance.
    assert agent.session_id is None


async def test_custom_tool_session_follow_up_needs_no_builtin_tools(monkeypatch, tmp_path):
    """An exposed agent persists and loads conversation history without lifecycle tools."""
    from agno.db.sqlite import SqliteDb

    monkeypatch.setattr(mcp_mod, "_resolve_user_id", lambda caller: None)
    model = _MockModel()
    histories = []

    async def record_stream(*args, **kwargs):
        histories.append([(message.role, message.content) for message in kwargs["messages"]])
        yield model._r

    monkeypatch.setattr(model, "ainvoke_stream", record_stream)
    agent = Agent(
        id="product-agent",
        model=model,
        db=SqliteDb(db_file=str(tmp_path / "sessions.db")),
        add_history_to_context=True,
        num_history_runs=3,
    )
    os = AgentOS(agents=[agent], mcp=MCPConfig(tools=[agent.as_tool(name="ask_product_agent")]))

    async with Client(build_mcp_server(os)) as client:
        assert {tool.name for tool in await client.list_tools()} == {"ask_product_agent"}
        first = await client.call_tool("ask_product_agent", {"message": "Remember the cycle is two weeks."})
        session_id = _result_session_id(first)
        assert session_id
        second = await client.call_tool(
            "ask_product_agent", {"message": "How long is the cycle?", "session_id": session_id}
        )

    assert _result_session_id(second) == session_id
    assert len(histories) == 2
    assert ("user", "Remember the cycle is two weeks.") in histories[1]
    assert ("assistant", "ok") in histories[1]
    assert ("user", "How long is the cycle?") in histories[1]


async def test_continue_run_targets_the_given_session_and_never_mints(monkeypatch):
    """continue_run must resume the exact session it was handed, never mint a new one --
    so the PAUSED -> continue_run HITL flow resolves the original run/session."""
    monkeypatch.setattr(mcp_mod, "_resolve_user_id", lambda caller: None)
    agent = _agent()
    captured: dict = {}

    async def fake_acontinue_run(*, run_id, session_id, user_id, requirements, stream=False):
        captured.update(run_id=run_id, session_id=session_id)
        return RunOutput(run_id=run_id, session_id=session_id, content="resumed")

    agent.acontinue_run = fake_acontinue_run  # type: ignore[method-assign]
    _bind_ownership(agent, "demo-agent", "orig-sess", "run-1")
    os = AgentOS(agents=[agent], mcp_server=True)

    result = await _call_tool(os, "continue_run", {"run_id": "run-1", "session_id": "orig-sess", "agent_id": agent.id})

    assert captured["session_id"] == "orig-sess"
    assert _result_session_id(result) == "orig-sess"


# ==================== Identity in custom tools ====================


async def test_custom_tool_user_id_is_injected_and_hidden(monkeypatch):
    """A custom tool that declares user_id gets the resolved subject, and clients can't see/set it."""
    monkeypatch.setattr(mcp_mod, "_resolve_user_id", lambda caller: "jwt-owner")

    async def ask(message: str, user_id: Optional[str] = None) -> str:
        return f"{message}:{user_id}"

    os = AgentOS(
        agents=[_agent()],
        mcp_server=MCPServerConfig(tools=[ask], enable_builtin_tools=False),
    )

    async with Client(build_mcp_server(os)) as client:
        schema = {t.name: t for t in await client.list_tools()}["ask"].input_schema
        props = schema.get("properties", {})
        assert "message" in props
        assert "user_id" not in props  # hidden from the client-facing schema
        result = await client.call_tool("ask", {"message": "hi"})

    assert result.data == "hi:jwt-owner"  # injected server-side


async def test_custom_tool_without_user_id_is_unchanged():
    """A tool that does not declare user_id is registered as-is (no injection)."""

    def echo(text: str) -> str:
        """Echo the text."""
        return text

    os = AgentOS(
        agents=[_agent()],
        mcp_server=MCPServerConfig(tools=[echo], enable_builtin_tools=False),
    )

    async with Client(build_mcp_server(os)) as client:
        props = {t.name: t for t in await client.list_tools()}["echo"].input_schema.get("properties", {})
        assert set(props) == {"text"}
        result = await client.call_tool("echo", {"text": "abc"})

    assert result.data == "abc"


async def test_custom_tool_can_use_native_ctx():
    """A custom tool can declare a FastMCP Context param; it is injected and hidden from clients."""

    async def whoami(ctx: Context) -> str:
        return f"ctx:{type(ctx).__name__}"

    os = AgentOS(
        agents=[_agent()],
        mcp_server=MCPServerConfig(tools=[whoami], enable_builtin_tools=False),
    )

    async with Client(build_mcp_server(os)) as client:
        props = {t.name: t for t in await client.list_tools()}["whoami"].input_schema.get("properties", {})
        assert "ctx" not in props
        result = await client.call_tool("whoami", {})

    assert result.data == "ctx:Context"


# ==================== Gating + middleware (HTTP layer) ====================

# A minimal MCP initialize request — enough to reach (or be blocked before) the MCP machinery.
_MCP_INIT_BODY = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
_MCP_HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}


async def _ok_tool(message: str) -> str:
    return message


@asynccontextmanager
async def _mcp_http_client(os: AgentOS):
    """Drive the full AgentOS app and hit /mcp through the whole stack.

    Auth lives on the parent app's single AuthMiddleware (not the mounted /mcp app),
    so requests must flow through the full app for the auth layer to run.
    """
    app = os.get_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        # base_url sets the default Host header. Use localhost so the default-on
        # rebinding protection for open servers allows it; host-gating tests override
        # the Host explicitly to exercise the reject path.
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            yield client


async def test_authorize_gate_rejects_unauthorized_caller():
    """The authorize predicate 401s a non-authorized caller before the MCP machinery runs."""
    os = AgentOS(
        agents=[_agent()],
        mcp_server=MCPServerConfig(
            tools=[_ok_tool],
            enable_builtin_tools=False,
            authorize=lambda user_id: user_id == "owner",  # no JWT here -> user_id is None -> rejected
        ),
    )
    async with _mcp_http_client(os) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_MCP_HEADERS)

    assert response.status_code == 401
    assert "unauthorized" in response.text.lower()


async def test_authorize_gate_allows_authorized_caller():
    """An allow-all authorize predicate lets the request through to the MCP machinery."""
    os = AgentOS(
        agents=[_agent()],
        mcp_server=MCPServerConfig(tools=[_ok_tool], enable_builtin_tools=False, authorize=lambda user_id: True),
    )
    async with _mcp_http_client(os) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_MCP_HEADERS)

    assert response.status_code == 200


def test_authorize_without_jwt_warns_at_startup(monkeypatch):
    """``authorize`` with ``authorization=False`` is a silent foot-gun: nothing populates
    ``request.state.user_id``, so the gate sees ``None`` on every call. Warn at startup so
    the user notices before discovering that every request is rejected (or, worse, allowed).
    """
    warnings: list = []
    monkeypatch.setattr("agno.utils.log.log_warning", lambda msg, *a, **kw: warnings.append(msg))

    os = AgentOS(
        agents=[_agent()],
        authorization=False,
        mcp_server=MCPServerConfig(
            tools=[_ok_tool],
            enable_builtin_tools=False,
            authorize=lambda user_id: user_id == "owner",
        ),
    )
    get_mcp_server(os)

    relevant = [w for w in warnings if "authorize" in w and "authorization=False" in w]
    assert relevant, f"expected an authorize-without-JWT warning, got: {warnings}"


def test_authorize_with_jwt_does_not_warn(monkeypatch):
    """Sanity check: the warning is only emitted in the misconfigured case."""
    warnings: list = []
    monkeypatch.setattr("agno.utils.log.log_warning", lambda msg, *a, **kw: warnings.append(msg))

    os = AgentOS(
        agents=[_agent()],
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=["dummy"]),
        mcp_server=MCPServerConfig(
            tools=[_ok_tool],
            enable_builtin_tools=False,
            authorize=lambda user_id: user_id == "owner",
        ),
    )
    get_mcp_server(os)

    relevant = [w for w in warnings if "authorize" in w and "authorization=False" in w]
    assert not relevant, f"unexpected authorize-without-JWT warning: {relevant}"


def _parent_auth_middleware(os: AgentOS):
    """The single AuthMiddleware on the parent app (covers REST + the mounted /mcp)."""
    app = os.get_app()
    return next(m for m in app.user_middleware if isinstance(m.cls, type) and issubclass(m.cls, AuthMiddleware))


def test_auth_middleware_carries_jwt_constraints():
    """``user_isolation`` / ``audience`` / ``admin_scope`` from ``AuthorizationConfig`` reach
    the single parent-app auth layer, which covers /mcp -- so a token that passes REST's
    audience check (or honours user_isolation / a custom admin scope) is held to the same
    constraints over /mcp (same middleware instance, no second layer to drift)."""
    os = AgentOS(
        agents=[_agent()],
        mcp_server=True,
        authorization=True,
        authorization_config=AuthorizationConfig(
            verification_keys=["dummy"],
            user_isolation=True,
            audience="myapi",
            admin_scope="admin",
        ),
    )
    mw = _parent_auth_middleware(os)
    assert mw.kwargs.get("user_isolation") is True
    assert mw.kwargs.get("audience") == "myapi"
    assert mw.kwargs.get("admin_scope") == "admin"


def test_auth_middleware_omits_unset_kwargs():
    """Unset optional kwargs must not be forwarded -- they shouldn't override the
    middleware's own defaults."""
    os = AgentOS(
        agents=[_agent()],
        mcp_server=True,
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=["dummy"]),
    )
    mw = _parent_auth_middleware(os)
    assert "user_isolation" not in mw.kwargs
    assert "audience" not in mw.kwargs
    assert "admin_scope" not in mw.kwargs


def test_mounted_mcp_app_carries_no_auth_middleware():
    """Auth lives only on the parent app; the mounted /mcp app has no auth layer of its own."""
    os = AgentOS(
        agents=[_agent()],
        mcp_server=True,
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=["dummy"]),
        settings=AgnoAPISettings(os_security_key="test-key"),
    )
    middleware = get_mcp_server(os).user_middleware
    names = [m.cls.__name__ for m in middleware]
    assert not any(isinstance(m.cls, type) and issubclass(m.cls, AuthMiddleware) for m in middleware)
    assert "_MCPKeyAuthMiddleware" not in names


async def test_custom_middleware_passthrough_runs():
    """App-provided middleware is added to the MCP app and runs on every request."""

    class HeaderMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):  # type: ignore[no-untyped-def]
            response = await call_next(request)
            response.headers["X-Passthrough"] = "1"
            return response

    os = AgentOS(
        agents=[_agent()],
        mcp_server=MCPServerConfig(
            tools=[_ok_tool],
            enable_builtin_tools=False,
            middleware=[Middleware(HeaderMiddleware)],
        ),
    )
    async with _mcp_http_client(os) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_MCP_HEADERS)

    assert response.headers.get("X-Passthrough") == "1"


# ==================== Built-in transport security (DNS-rebinding) ====================


def _headers(host: Optional[str] = None, origin: Optional[str] = None) -> dict:
    headers = dict(_MCP_HEADERS)
    if host is not None:
        headers["Host"] = host
    if origin is not None:
        headers["Origin"] = origin
    return headers


def _security_os(**kwargs) -> AgentOS:
    return AgentOS(
        agents=[_agent()],
        mcp_server=MCPServerConfig(tools=[_ok_tool], enable_builtin_tools=False, **kwargs),
    )


async def test_transport_security_allows_localhost_by_default():
    """With allowed_hosts set (even to []), localhost is allowed out of the box."""
    async with _mcp_http_client(_security_os(allowed_hosts=[])) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_headers(host="localhost:7777"))
    assert response.status_code == 200


async def test_transport_security_rejects_unknown_host():
    """A rebound / unknown Host is rejected with 400 before the MCP machinery runs."""
    async with _mcp_http_client(_security_os(allowed_hosts=[])) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_headers(host="evil.example.com"))
    assert response.status_code == 400
    assert "invalid_host" in response.text


async def test_transport_security_allows_configured_deploy_host():
    """The configured deploy host is allowed alongside the localhost defaults."""
    async with _mcp_http_client(_security_os(allowed_hosts=["myapp.com"])) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_headers(host="myapp.com"))
    assert response.status_code == 200


async def test_transport_security_rejects_unknown_origin():
    """A present-but-unknown Origin is rejected even when the Host is allowed."""
    async with _mcp_http_client(_security_os(allowed_hosts=[])) as client:
        response = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers=_headers(host="localhost", origin="http://evil.example.com")
        )
    assert response.status_code == 400
    assert "invalid_origin" in response.text


async def test_transport_security_allows_an_origin_the_cors_policy_admits():
    """A browser origin AgentOS already trusts for REST is trusted on the MCP surface too.

    The operator UI reads the card and runs tools from its own origin. Admitting that origin
    only under ``PublicSurface(enforce_browser_origins=True)`` rejected it with
    ``invalid_origin`` on every plain local server, while ``/config`` answered the same page.
    """
    from agno.os import CORSConfig

    os = AgentOS(
        agents=[_agent()],
        cors=CORSConfig(origins=["https://ui.example"]),
        mcp_server=MCPServerConfig(tools=[_ok_tool], enable_builtin_tools=False, allowed_hosts=[]),
    )
    async with _mcp_http_client(os) as client:
        card = await client.get("/mcp/server-card", headers={"Host": "localhost", "Origin": "https://ui.example"})
        transport = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers=_headers(host="localhost", origin="https://ui.example")
        )
        other = await client.get("/mcp/server-card", headers={"Host": "localhost", "Origin": "https://other.example"})

    assert card.status_code == 200, card.text
    assert transport.status_code == 200, transport.text
    # The policy, not the presence of an Origin header, is what admits a page.
    assert other.status_code == 400
    assert "invalid_origin" in other.text


async def test_open_server_gets_default_rebinding_protection():
    """An OPEN server (no JWT, no security key) with no allowed_hosts still gets localhost-only
    protection by default: a rebound / non-localhost Host is rejected. This is the one config a
    malicious web page could drive, so it must not serve anonymous cross-host requests."""
    async with _mcp_http_client(_security_os()) as client:
        rejected = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_headers(host="evil.example.com"))
        allowed = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_headers(host="localhost:7777"))
    assert rejected.status_code == 400
    assert "invalid_host" in rejected.text
    assert allowed.status_code == 200


async def test_authenticated_server_does_not_gate_hosts_by_default():
    """A server with auth configured relies on the bearer token to defeat rebinding, so its real
    deployed hostname is not gated without allowed_hosts (no 421/400 regression). The security key
    still guards the request; the Host itself passes."""
    async with _mcp_http_client(_auth_os(security_key="test-key")) as client:
        response = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_bearer("test-key"), "Host": "myapp.example.com"}
        )
    assert response.status_code == 200


def test_manual_jwt_middleware_on_base_app_is_not_open():
    """A base_app carrying a manually installed JWTMiddleware is authenticated, so /mcp must not
    be treated as open: no default localhost host gate is added (its deployed hostname would
    otherwise be 400'd). Mirrors get_effective_auth_mode / the /info auth-mode detection, which
    both recognize the manual-middleware path."""
    from fastapi import FastAPI

    from agno.os.middleware.jwt import JWTMiddleware

    base = FastAPI()
    base.add_middleware(JWTMiddleware, validate=False)  # validate=False counts as a JWT key source
    os = AgentOS(
        agents=[_agent()],
        base_app=base,
        mcp_server=MCPServerConfig(tools=[_ok_tool], enable_builtin_tools=False),
    )
    assert mcp_mod._mcp_server_is_open(os) is False
    names = [m.cls.__name__ for m in get_mcp_server(os).user_middleware]
    assert "_MCPTransportSecurityMiddleware" not in names


# ==================== Security key + service account auth (non-JWT modes) ====================

# Router dependencies never run for mounted sub-apps, so in non-JWT modes /mcp gets its own
# middleware mirroring the REST rules (agno.os.auth.get_authentication_dependency).


def _sqlite_db(tmp_path):
    from agno.db.sqlite import SqliteDb

    return SqliteDb(db_file=str(tmp_path / "mcp_auth_test.db"))


def _mint_pat(db, name="mcp-bot", revoked=False):
    """Create a service account directly in the db and return its plaintext token."""
    plaintext, token_hash, token_prefix = generate_token()
    now = int(time.time())
    account = ServiceAccount(
        id=str(uuid4()),
        name=name,
        token_hash=token_hash,
        token_prefix=token_prefix,
        scopes=["agents:run"],
        created_at=now,
        revoked_at=now if revoked else None,
    )
    db.create_service_account(account.to_dict())
    return plaintext


def _auth_os(security_key=None, db=None, **config_kwargs) -> AgentOS:
    return AgentOS(
        agents=[_agent()],
        db=db,
        settings=AgnoAPISettings(os_security_key=security_key),
        mcp_server=MCPServerConfig(tools=[_ok_tool], enable_builtin_tools=False, **config_kwargs),
    )


def _bearer(token: str) -> dict:
    return {**_MCP_HEADERS, "Authorization": f"Bearer {token}"}


async def test_security_key_mode_rejects_missing_token():
    async with _mcp_http_client(_auth_os(security_key="test-key")) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_MCP_HEADERS)
    assert response.status_code == 401
    assert response.json()["detail"] == "Authorization header required"


async def test_security_key_mode_rejects_invalid_token():
    async with _mcp_http_client(_auth_os(security_key="test-key")) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_bearer("wrong-key"))
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid authentication token"


async def test_security_key_mode_accepts_the_key():
    async with _mcp_http_client(_auth_os(security_key="test-key")) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_bearer("test-key"))
    assert response.status_code == 200


async def test_security_key_mode_accepts_raw_token():
    """A raw (non-Bearer) Authorization header is accepted, like the JWT middleware."""
    headers = {**_MCP_HEADERS, "Authorization": "test-key"}
    async with _mcp_http_client(_auth_os(security_key="test-key")) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=headers)
    assert response.status_code == 200


async def test_security_key_mode_accepts_valid_pat_and_attributes(tmp_path):
    """A valid agno_pat token authenticates, and the account principal + scopes land on
    request.state so _resolve_user_id attributes tool calls to sa:<name>."""
    db = _sqlite_db(tmp_path)
    pat = _mint_pat(db)
    captured: dict = {}

    class _CaptureState(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):  # type: ignore[no-untyped-def]
            response = await call_next(request)
            captured["user_id"] = getattr(request.state, "user_id", None)
            captured["scopes"] = getattr(request.state, "scopes", None)
            return response

    os = _auth_os(security_key="test-key", db=db, middleware=[Middleware(_CaptureState)])
    async with _mcp_http_client(os) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_bearer(pat))

    assert response.status_code == 200
    assert captured["user_id"] == "sa:mcp-bot"
    assert captured["scopes"] == ["agents:run"]


async def test_security_key_mode_rejects_revoked_pat(tmp_path):
    db = _sqlite_db(tmp_path)
    pat = _mint_pat(db, revoked=True)
    async with _mcp_http_client(_auth_os(security_key="test-key", db=db)) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_bearer(pat))
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired service account token"


async def test_pat_without_db_gets_service_accounts_disabled_401():
    """Without a db there is no verifier: a PAT gets REST's 'not enabled' 401, not a key check."""
    async with _mcp_http_client(_auth_os(security_key="test-key")) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_bearer("agno_pat_notenabled0000000"))
    assert response.status_code == 401
    assert response.json()["detail"] == "Service accounts are not enabled on this AgentOS instance"


async def test_open_mode_with_db_stays_open_and_ignores_stale_pats(tmp_path):
    """A db-only AgentOS (no security key, no JWT) installs no auth layer on /mcp.

    The verifier still lives on app.state (the WS authenticate action and manually
    added JWTMiddleware resolve it at request time), but no middleware runs for the
    mounted app, so a stale ``agno_pat_...`` in a client is ignored -- same as any
    other bearer on an open instance.
    """
    db = _sqlite_db(tmp_path)
    async with _mcp_http_client(_auth_os(security_key=None, db=db)) as client:
        open_response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_MCP_HEADERS)
        stale_pat_response = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers=_bearer("agno_pat_invalid00000000000")
        )
    assert open_response.status_code == 200
    # Stale PAT passes through anonymously: no auth middleware is installed on an
    # open instance, so nothing is looking at the token.
    assert stale_pat_response.status_code == 200


def test_no_auth_mode_installs_no_auth_layer():
    """No security key and no db (no verifier): no auth middleware anywhere, /mcp stays open."""
    os = _auth_os(security_key=None)
    assert not any(isinstance(m.cls, type) and issubclass(m.cls, AuthMiddleware) for m in os.get_app().user_middleware)
    assert not any(
        isinstance(m.cls, type) and issubclass(m.cls, AuthMiddleware) for m in get_mcp_server(os).user_middleware
    )


async def test_no_auth_mode_stays_open():
    async with _mcp_http_client(_auth_os(security_key=None)) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_MCP_HEADERS)
    assert response.status_code == 200


class _FakeVerifier:
    def __init__(self, status):
        self.status = status

    async def verify(self, token, client_key=None):
        return ServiceAccountVerification(status=self.status)


@pytest.mark.parametrize(
    "status,expected_status_code",
    [(VerificationStatus.THROTTLED, 429), (VerificationStatus.UNAVAILABLE, 503)],
)
async def test_pat_verifier_statuses_map_like_rest(tmp_path, status, expected_status_code):
    """THROTTLED -> 429 and UNAVAILABLE -> 503, matching the REST path in agno.os.auth."""
    os = _auth_os(security_key="test-key", db=_sqlite_db(tmp_path))
    os._service_account_verifier = _FakeVerifier(status)
    async with _mcp_http_client(os) as client:
        response = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_bearer("agno_pat_whatever0000000000"))
    assert response.status_code == expected_status_code


def test_mounted_mcp_middleware_layer_position():
    """The mounted /mcp app's own layers stay ordered transport security -> app middleware
    -> authorize gate (add_middleware wraps outside-in). Auth is not among them -- it ran
    on the parent app before the request reached the mount."""

    class _Passthrough(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):  # type: ignore[no-untyped-def]
            return await call_next(request)

    os = _auth_os(
        security_key="test-key",
        allowed_hosts=[],
        middleware=[Middleware(_Passthrough)],
        authorize=lambda user_id: True,
    )
    names = [m.cls.__name__ for m in get_mcp_server(os).user_middleware]
    expected_order = [
        "_MCPTransportSecurityMiddleware",
        "_Passthrough",
        "_MCPAuthorizeMiddleware",
    ]
    positions = [names.index(name) for name in expected_order]
    assert positions == sorted(positions), f"unexpected middleware order: {names}"


# ==================== mcp_server property ====================


async def test_assigning_config_to_mcp_server_attribute_applies_config():
    def ping() -> str:
        """Return pong."""
        return "pong"

    os = AgentOS(agents=[_agent()])
    os.mcp_server = MCPServerConfig(tools=[ping], enable_builtin_tools=False)
    assert os.mcp_server is True
    assert os.mcp_config is not None
    assert await _tool_names(os) == {"ping"}


def test_managed_role_provider_is_mirrored_onto_mcp_subapp():
    """The MCP tools are a mounted sub-app whose ``request.app`` is the sub-app, not the
    main AgentOS app. The tool gate resolves its AuthorizationProvider from that ``.app``,
    so a managed-roles / custom provider must be mirrored onto the sub-app's state. Without
    the mirror the gate silently falls back to the default ScopeAuthorizationProvider and a
    scope-less (role-only) token is denied every tool -- managed RBAC degrades to scope-only
    over MCP. This locks the mirror in.
    """
    import tempfile

    from agno.db.sqlite import SqliteDb
    from agno.os.authz import Authorization

    with tempfile.NamedTemporaryFile(suffix=".db") as f:
        roles = Authorization(db=SqliteDb(db_file=f.name), verification_keys=["x" * 40], algorithm="HS256")
        roles.set_role_scopes("admin", ["agent_os:admin"])
        os = AgentOS(
            id="mcp-authz",
            agents=[_agent()],
            mcp_server=True,
            authorization=roles,
        )
        app = os.get_app()
        main_provider = getattr(app.state, "authorization_provider", None)
        assert main_provider is not None, "main app should carry the managed-role provider"
        sub_provider = getattr(getattr(os._mcp_app, "state", None), "authorization_provider", None)
        assert sub_provider is main_provider, "MCP sub-app must resolve the SAME provider as the main app"


def test_authz_mirror_survives_a_rebuilt_mcp_subapp():
    """The mirror lives next to the mount, so a REBUILT sub-app gets it re-applied.

    Previously the mirror happened only at seed time, which was correct purely because
    _mcp_app is built once and never replaced. If anything ever rebuilds it (or remounts
    onto a fresh app), a seed-time-only mirror would leave the new sub-app with no
    provider -- silently degrading managed-role RBAC to scope-only over MCP, the exact
    bug this guards. Simulate the rebuild and assert the state is restored.
    """
    import tempfile

    from agno.db.sqlite import SqliteDb
    from agno.os.authz import Authorization
    from agno.os.authz.audit import LoggingAuditSink

    with tempfile.NamedTemporaryFile(suffix=".db") as f:
        sink = LoggingAuditSink()
        roles = Authorization(db=SqliteDb(db_file=f.name), verification_keys=["x" * 40], algorithm="HS256", audit=sink)
        roles.set_role_scopes("admin", ["agent_os:admin"])
        os = AgentOS(
            id="mcp-mirror",
            agents=[_agent()],
            mcp_server=True,
            authorization=roles,
        )
        app = os.get_app()
        provider = app.state.authorization_provider
        assert os._mcp_app.state.authorization_provider is provider
        assert os._mcp_app.state.authz_audit is sink

        # Simulate a rebuilt sub-app by clearing the state a fresh one would not have.
        sub = os._mcp_app
        for attr in ("authorization_provider", "authz_audit"):
            delattr(sub.state, attr)
        assert not hasattr(sub.state, "authorization_provider")

        # Re-mounting must restore both, rather than leaving the gate scope-only.
        os._mount_mcp_app(app)
        assert sub.state.authorization_provider is provider
        assert sub.state.authz_audit is sink


def test_mcp_identity_bridge_carries_the_role_store_for_first_provision():
    """The MCP path provisions a first-time user itself, since mcp_auth exempts /mcp from the
    parent AuthMiddleware. Granting that user their default role needs the managed role store,
    which lives on the Authorization object, not on AuthorizationConfig. If the bridge does not
    carry it, an MCP-first user is created but lands with no role: usable over HTTP, inert over
    MCP.
    """
    import tempfile

    from agno.db.sqlite import SqliteDb
    from agno.os.authz import Authorization
    from agno.os.mcp import _identity_bridge_kwargs

    with tempfile.NamedTemporaryFile(suffix=".db") as f:
        db = SqliteDb(db_file=f.name)
        authz = Authorization(db=db, verification_keys=["x" * 40], algorithm="HS256")
        authz.define_role("viewer", ["agents:*:read"], default=True)
        authz.define_role("admin", ["agent_os:admin"])
        # The directory (and auto_provision) is a top-level concern now, a peer of user_isolation.
        os = AgentOS(
            id="mcp-provision", db=db, agents=[_agent()], mcp_server=True, user_directory=True, authorization=authz
        )
        os.get_app()

        kw = _identity_bridge_kwargs(os)
        assert kw["role_store"] is authz  # the object owns the roles, so the default role can be granted
        assert kw["user_auto_provision"] is True


# ----------------------------- stateless transport -----------------------------


def _captured_http_app_kwargs(monkeypatch, os_instance) -> dict:
    """Build the MCP app, returning the kwargs handed to fastmcp's ``http_app``."""
    captured: dict = {}
    real_build = mcp_mod.build_mcp_server

    def _spy_build(os_arg):
        server = real_build(os_arg)
        real_http_app = server.http_app

        def _spy_http_app(**kwargs):
            captured.update(kwargs)
            return real_http_app(**kwargs)

        # functools.wraps keeps the signature that get_mcp_server introspects.
        _spy_http_app.__signature__ = inspect.signature(real_http_app)  # type: ignore[attr-defined]
        monkeypatch.setattr(server, "http_app", _spy_http_app)
        return server

    monkeypatch.setattr(mcp_mod, "build_mcp_server", _spy_build)
    get_mcp_server(os_instance)
    return captured


def test_stateless_defaults_off_and_is_not_passed(monkeypatch):
    """Default config leaves fastmcp's own default in place rather than forcing False."""
    os = AgentOS(agents=[_agent()], mcp=MCPConfig(default_tools=True))

    kwargs = _captured_http_app_kwargs(monkeypatch, os)

    assert "stateless_http" not in kwargs


def test_stateless_true_is_passed_to_http_app(monkeypatch):
    """The stateless flag reaches fastmcp as ``stateless_http=True``."""
    os = AgentOS(agents=[_agent()], mcp=MCPConfig(default_tools=True, stateless=True))

    kwargs = _captured_http_app_kwargs(monkeypatch, os)

    assert kwargs["stateless_http"] is True


def test_stateless_is_not_passed_for_plain_mcp_true(monkeypatch):
    """``mcp=True`` builds no MCPConfig, so the flag is simply absent."""
    os = AgentOS(agents=[_agent()], mcp=True)

    kwargs = _captured_http_app_kwargs(monkeypatch, os)

    assert "stateless_http" not in kwargs


def test_stateless_config_field_defaults_to_false():
    assert MCPConfig(default_tools=True).stateless is False
    assert MCPConfig(default_tools=True, stateless=True).stateless is True


# ----------------------------- server identity -----------------------------


def test_server_identity_defaults_to_the_agentos_name_and_version():
    os = AgentOS(name="Ops OS", version="2.3.4", agents=[_agent()], mcp=True)

    server = build_mcp_server(os)

    assert server.name == "Ops OS"
    assert server.version == "2.3.4"
    assert server.instructions is None


def test_server_identity_without_any_value_keeps_the_fastmcp_defaults():
    """No name or version anywhere: the server is called AgentOS and reports fastmcp's version."""
    import fastmcp

    server = build_mcp_server(AgentOS(agents=[_agent()], mcp=True))

    assert server.name == "AgentOS"
    assert server.version == fastmcp.__version__
    assert server.instructions is None


def test_mcp_config_identity_overrides_the_agentos_values():
    os = AgentOS(
        name="Docs AgentOS",
        version="0.1.0",
        agents=[_agent()],
        mcp=MCPConfig(
            default_tools=True, name="Docs", version="1.0.0", instructions="Prefer the docs over prior knowledge."
        ),
    )

    server = build_mcp_server(os)

    assert server.name == "Docs"
    assert server.version == "1.0.0"
    assert server.instructions == "Prefer the docs over prior knowledge."


async def test_initialize_response_carries_name_version_and_instructions():
    """The values reach a client through the handshake, not only the server object."""
    os = AgentOS(
        agents=[_agent()],
        mcp=MCPConfig(default_tools=True, name="Docs", version="1.0.0", instructions="Cite the page you used."),
    )

    async with Client(build_mcp_server(os), mode="legacy") as client:
        result = client.initialize_result

    assert result is not None
    assert result.server_info.name == "Docs"
    assert result.server_info.version == "1.0.0"
    assert result.instructions == "Cite the page you used."


# ----------------------------- server card -----------------------------

SERVER_CARD_SCHEMA = "https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json"


def _docs_os(**mcp_kwargs) -> AgentOS:
    mcp_kwargs.setdefault("default_tools", True)
    return AgentOS(
        name="Docs AgentOS",
        version="1.0.0",
        description="Search the docs.",
        agents=[_agent()],
        mcp=MCPConfig(name="Agno Docs", allowed_hosts=["example.com"], **mcp_kwargs),
    )


@asynccontextmanager
async def _mcp_client(app, base_url: str = "http://example.com") -> AsyncIterator[httpx.AsyncClient]:
    """An HTTP client on the app with its lifespan running, so fastmcp's transport is live."""
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base_url) as client:
            yield client


def test_card_name_is_reverse_dns_and_slugged():
    assert mcp_mod._card_name("docs.agno.com", "Agno Docs AgentOS") == "com.agno.docs/agno-docs-agentos"
    assert mcp_mod._card_name("localhost", "Ops") == "localhost/ops"
    assert mcp_mod._card_name("[::1]", "") == "localhost/agentos"
    assert mcp_mod._card_name("127.0.0.1", "Ops") == "localhost/ops"


async def test_server_card_describes_the_server_and_its_endpoint(monkeypatch):
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    os = _docs_os()
    os.description = "Search the docs — café."
    app = get_mcp_server(os)

    async with _mcp_client(app) as client:
        response = await client.get("/mcp/server-card", headers={"accept": "application/mcp-server-card+json"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/mcp-server-card+json")
    assert response.headers["access-control-allow-origin"] == "*"
    assert response.headers["cache-control"] == "public, max-age=300"
    assert response.text.startswith('{\n  "$schema": ')
    assert "Search the docs — café." in response.text
    assert int(response.headers["content-length"]) == len(response.content)
    card = response.json()
    # The tool entries have their own tests; everything else is pinned exactly.
    assert {key: value for key, value in card.items() if key != "tools"} == {
        "$schema": SERVER_CARD_SCHEMA,
        "name": "com.example/agno-docs",
        "title": "Agno Docs",
        "version": "1.0.0",
        "description": "Search the docs — café.",
        "remotes": [{"type": "streamable-http", "url": "http://example.com/mcp"}],
    }


async def test_server_card_endpoint_follows_the_proxy_headers(monkeypatch):
    """A forwarded host is advertised only when it is itself an allowed host."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    os = AgentOS(
        name="Docs AgentOS",
        version="1.0.0",
        description="Search the docs.",
        agents=[_agent()],
        mcp=MCPConfig(default_tools=True, name="Agno Docs", allowed_hosts=["example.com", "docs.agno.com"]),
    )
    app = get_mcp_server(os)

    async with _mcp_client(app) as client:
        response = await client.get(
            "/mcp/server-card", headers={"x-forwarded-proto": "https", "x-forwarded-host": "docs.agno.com"}
        )

    card = response.json()
    assert card["remotes"][0]["url"] == "https://docs.agno.com/mcp"
    assert card["name"] == "com.agno.docs/agno-docs"


async def test_gated_server_card_declares_the_bearer_header(monkeypatch):
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: False)
    app = get_mcp_server(_docs_os())

    async with _mcp_client(app) as client:
        card = (await client.get("/mcp/server-card")).json()

    assert card["remotes"][0]["headers"] == [
        {"name": "Authorization", "description": "Bearer token", "isRequired": True, "isSecret": True}
    ]


async def test_browser_get_on_mcp_redirects_to_the_card():
    app = get_mcp_server(_docs_os())

    async with _mcp_client(app) as client:
        for path in ("/mcp", "/mcp/"):
            response = await client.get(path, headers={"accept": "text/html,*/*"})
            assert response.status_code == 302, path
            assert response.headers["location"] == "/mcp/server-card"
        # An MCP client's GET (it always accepts text/event-stream) is left to fastmcp.
        response = await client.get("/mcp", headers={"accept": "text/event-stream"})
        assert response.status_code != 302


async def test_server_card_can_be_turned_off():
    app = get_mcp_server(_docs_os(server_card=False))

    async with _mcp_client(app) as client:
        assert (await client.get("/mcp/server-card")).status_code == 404
        assert (await client.get("/mcp", headers={"accept": "text/html"})).status_code == 406


async def test_server_card_is_public_on_an_authorized_agentos():
    os = AgentOS(
        agents=[_agent()],
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=["dummy"]),
        mcp=True,
    )
    app = os.get_app()

    async with _mcp_client(app, base_url="http://localhost") as client:
        assert (await client.get("/mcp/server-card")).status_code == 200
        assert (await client.get("/sessions")).status_code == 401  # the auth layer is on
        # The endpoint itself stays behind the auth layer; only the card is public.
        assert (await client.get("/mcp", headers={"accept": "text/html"})).status_code == 401


@pytest.mark.parametrize(
    "accept",
    ["text/event-stream", "TEXT/EVENT-STREAM", "Text/Event-Stream", "application/json, text/event-stream"],
)
async def test_an_mcp_clients_get_is_never_redirected_whatever_the_header_case(accept):
    """Media types are case-insensitive, so an MCP client must reach fastmcp in any casing."""
    app = get_mcp_server(_docs_os())

    async with _mcp_client(app) as client:
        assert (await client.get("/mcp", headers={"accept": accept})).status_code != 302


@pytest.mark.parametrize("accept", ["text/html", "text/html,application/xhtml+xml,*/*;q=0.8", "*/*", ""])
async def test_a_browser_get_is_still_redirected(accept):
    """A bare wildcard is a browser, not an MCP client: the redirect is the point of the card."""
    app = get_mcp_server(_docs_os())

    async with _mcp_client(app) as client:
        response = await client.get("/mcp", headers={"accept": accept})

    assert response.status_code == 302
    assert response.headers["location"] == "/mcp/server-card"


async def test_card_version_matches_the_runtime_server_info(monkeypatch):
    """The extension expects the card's identity to match what the runtime reports."""
    import fastmcp

    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    os = AgentOS(
        name="Docs AgentOS",
        description="Search the docs.",
        agents=[_agent()],
        mcp=MCPConfig(default_tools=True, name="Agno Docs", allowed_hosts=["example.com"]),
    )
    app = get_mcp_server(os)

    async with _mcp_client(app) as client:
        card = (await client.get("/mcp/server-card")).json()

    # Required by the schema and must agree with serverInfo.version, which fastmcp defaults
    # to its own version when the deployment configures none.
    assert card["version"] == build_mcp_server(os).version == fastmcp.__version__


async def test_card_publishes_a_configured_version(monkeypatch):
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    app = get_mcp_server(_docs_os(version="2.5.0"))

    async with _mcp_client(app) as client:
        card = (await client.get("/mcp/server-card")).json()

    assert card["version"] == "2.5.0"


async def test_forwarded_headers_are_ignored_without_allowed_hosts(monkeypatch):
    """The card is publicly cacheable, so an unvalidated forwarded host must not reach it."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    os = AgentOS(
        name="Docs AgentOS",
        version="1.0.0",
        description="Search the docs.",
        agents=[_agent()],
        mcp=MCPConfig(default_tools=True, name="Agno Docs"),
    )
    app = get_mcp_server(os)

    async with _mcp_client(app, base_url="http://localhost") as client:
        response = await client.get(
            "/mcp/server-card",
            headers={"x-forwarded-proto": "https", "x-forwarded-host": "evil.attacker.com"},
        )

    card = response.json()
    assert "evil.attacker.com" not in card["remotes"][0]["url"]
    assert card["remotes"][0]["url"] == "https://localhost/mcp"
    assert "attacker" not in card["name"]


async def test_forwarded_proto_is_honoured_without_a_forwarded_host(monkeypatch):
    """A TLS-terminating proxy (Render, ALB) sends X-Forwarded-Proto but no X-Forwarded-Host."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: False)
    os = AgentOS(name="Docs AgentOS", agents=[_agent()], mcp=MCPConfig(default_tools=True, name="Agno Docs"))
    app = get_mcp_server(os)

    async with _mcp_client(app, base_url="http://agentos.onrender.com") as client:
        card = (await client.get("/mcp/server-card", headers={"x-forwarded-proto": "https"})).json()

    assert card["remotes"][0]["url"] == "https://agentos.onrender.com/mcp"


@pytest.mark.parametrize("proto", ["http, https", "https, http", "HTTPS"])
async def test_any_https_in_a_forwarded_proto_chain_upgrades_the_card(monkeypatch, proto):
    """Proxies may append to the header, so https anywhere in the chain means the client used TLS."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: False)
    os = AgentOS(name="Docs AgentOS", agents=[_agent()], mcp=MCPConfig(default_tools=True, name="Agno Docs"))
    app = get_mcp_server(os)

    async with _mcp_client(app, base_url="http://agentos.onrender.com") as client:
        card = (await client.get("/mcp/server-card", headers={"x-forwarded-proto": proto})).json()

    assert card["remotes"][0]["url"] == "https://agentos.onrender.com/mcp"


async def test_the_card_varies_on_the_headers_that_shape_it(monkeypatch):
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    app = get_mcp_server(_docs_os())

    async with _mcp_client(app) as client:
        vary = (await client.get("/mcp/server-card")).headers["vary"]

    assert "X-Forwarded-Host" in vary
    assert "Host" in vary


async def test_a_configured_url_is_authoritative_and_ignores_forwarded_headers(monkeypatch):
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    app = get_mcp_server(_docs_os(server_card_url="https://docs.agno.com/mcp"))

    async with _mcp_client(app) as client:
        response = await client.get("/mcp/server-card", headers={"x-forwarded-host": "evil.attacker.com"})

    assert response.json()["remotes"][0]["url"] == "https://docs.agno.com/mcp"
    assert response.headers["vary"] == "Origin"


async def test_card_fields_are_clipped_to_the_schema_limits(monkeypatch):
    """The schema caps title/description at 100 and name at 200; AgentOS text is unbounded."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    os = AgentOS(
        name="Docs AgentOS",
        version="1.0.0",
        description="d" * 400,
        agents=[_agent()],
        mcp=MCPConfig(default_tools=True, name="N" * 400, allowed_hosts=["example.com"]),
    )
    app = get_mcp_server(os)

    async with _mcp_client(app) as client:
        card = (await client.get("/mcp/server-card")).json()

    assert len(card["description"]) <= 100
    assert len(card["title"]) <= 100
    assert len(card["name"]) <= 200


# The constraints the MCP Server Card schema puts on the fields this card publishes.
# Mirrored here so the card is checked without fetching the schema over the network.
_CARD_FIELD_RULES = {
    "name": {"max": 200, "min": 3, "pattern": r"^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$"},
    "title": {"max": 100, "min": 1},
    "description": {"max": 100, "min": 1},
    "version": {"max": 255},
}


@pytest.mark.parametrize(
    "description, server_name",
    [
        ("Search the docs.", "Agno Docs"),
        ("d" * 400, "N" * 400),  # unbounded AgentOS text must not produce an invalid card
        ("d", "N"),
    ],
)
async def test_the_card_conforms_to_the_server_card_schema(monkeypatch, description, server_name):
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    os = AgentOS(
        name="Docs AgentOS",
        version="1.0.0",
        description=description,
        agents=[_agent()],
        mcp=MCPConfig(default_tools=True, name=server_name, allowed_hosts=["example.com"]),
    )
    app = get_mcp_server(os)

    async with _mcp_client(app) as client:
        card = (await client.get("/mcp/server-card")).json()

    # Required by the schema.
    for field in ("$schema", "description", "name", "version"):
        assert field in card, field

    for field, rule in _CARD_FIELD_RULES.items():
        value = card[field]
        assert len(value) <= rule["max"], f"{field} too long: {len(value)}"
        assert len(value) >= rule.get("min", 0), f"{field} too short: {len(value)}"
        if "pattern" in rule:
            assert re.fullmatch(rule["pattern"], value), f"{field} violates the schema pattern: {value!r}"


async def test_an_unlisted_forwarded_host_is_not_advertised(monkeypatch):
    """X-Forwarded-Host is attacker-controlled even when the request's own Host is allowed."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    os = AgentOS(
        name="Docs AgentOS",
        version="1.0.0",
        description="Search the docs.",
        agents=[_agent()],
        mcp=MCPConfig(default_tools=True, name="Agno Docs", allowed_hosts=["docs.agno.com"]),
    )
    app = get_mcp_server(os)

    async with _mcp_client(app, base_url="http://docs.agno.com") as client:
        card = (
            await client.get(
                "/mcp/server-card",
                headers={"x-forwarded-proto": "https", "x-forwarded-host": "evil.attacker.com"},
            )
        ).json()

    assert "evil.attacker.com" not in card["remotes"][0]["url"]
    assert "attacker" not in card["name"]
    assert card["remotes"][0]["url"] == "https://docs.agno.com/mcp"


def test_card_name_keeps_its_slash_when_the_host_is_very_long():
    """The schema requires exactly one slash; clipping the joined string could drop it."""
    name = mcp_mod._card_name(".".join(["segment"] * 80), "Ops")

    assert len(name) <= 200
    assert re.fullmatch(r"^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$", name), name
    assert name.endswith("/ops")


def test_card_name_keeps_its_namespace_when_the_server_name_is_very_long():
    name = mcp_mod._card_name("docs.agno.com", "N" * 400)

    assert len(name) <= 200
    assert re.fullmatch(r"^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$", name), name
    assert name.startswith("com.agno.docs/")


@pytest.mark.parametrize(
    "url",
    [
        "/relative/mcp",
        "ftp://docs.agno.com/mcp",
        "javascript:alert(1)",
        "not a url",
        "https:///mcp",
        "https://exa mple.com/mcp",  # whitespace inside the host
        "http://:80/mcp",  # port with no host
        "https://docs.agno.com/mcp\nX-Injected: y",  # newline must not be quietly stripped
        "https://docs.agno.com:notaport/mcp",  # non-numeric port
        "https://a\tb.com/mcp",  # tab inside the host
        "https://[bad/mcp",  # unterminated ipv6 literal
    ],
)
def test_server_card_url_must_be_an_absolute_http_url(url):
    """The value is published verbatim as the endpoint, so it is checked at construction."""
    with pytest.raises(ValueError, match="absolute http"):
        MCPConfig(default_tools=True, name="Agno Docs", server_card_url=url)


@pytest.mark.parametrize(
    "url",
    [
        "https://user:secret@docs.agno.com/mcp",
        "https://token@docs.agno.com/mcp",
        "https://evil.com@docs.agno.com/mcp",
    ],
)
def test_server_card_url_must_not_carry_credentials(url):
    """The card is published publicly, so a userinfo segment would leak whatever it holds."""
    with pytest.raises(ValueError, match="must not contain credentials"):
        MCPConfig(default_tools=True, name="Agno Docs", server_card_url=url)


@pytest.mark.parametrize("url", ["http://localhost:7777/mcp", "https://docs.agno.com/mcp", "http://127.0.0.1:7777/mcp"])
def test_a_valid_server_card_url_is_accepted(url):
    assert MCPConfig(default_tools=True, name="Agno Docs", server_card_url=url).server_card_url == url


@pytest.mark.parametrize("proto", ["javascript", "ftp", "file", "HTTPS"])
async def test_only_http_schemes_are_taken_from_the_forwarded_proto(monkeypatch, proto):
    """The header is caller-supplied; anything but http(s) must not reach the advertised URL."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    os = AgentOS(
        name="Docs AgentOS",
        version="1.0.0",
        description="Search the docs.",
        agents=[_agent()],
        mcp=MCPConfig(default_tools=True, name="Agno Docs", allowed_hosts=["docs.agno.com"]),
    )
    app = get_mcp_server(os)

    async with _mcp_client(app, base_url="http://docs.agno.com") as client:
        card = (
            await client.get(
                "/mcp/server-card",
                headers={"x-forwarded-host": "docs.agno.com", "x-forwarded-proto": proto},
            )
        ).json()

    url = card["remotes"][0]["url"]
    assert url.startswith(("http://", "https://")), url
    assert proto.lower() not in url or proto.lower() == "https"


@pytest.mark.parametrize(
    "written, published",
    [
        ("HTTPS://docs.agno.com/mcp", "https://docs.agno.com/mcp"),
        ("Http://docs.agno.com/mcp", "http://docs.agno.com/mcp"),
        ("HTTP://[::1]:7777/mcp", "http://[::1]:7777/mcp"),
    ],
)
def test_an_uppercase_scheme_is_lowercased(written, published):
    """The card's URL pattern matches lowercase http(s):// only."""
    assert MCPConfig(default_tools=True, name="Agno Docs", server_card_url=written).server_card_url == published


async def test_the_published_url_always_matches_the_schema_pattern(monkeypatch):
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    app = get_mcp_server(_docs_os(server_card_url="HTTPS://docs.agno.com/mcp"))

    async with _mcp_client(app) as client:
        url = (await client.get("/mcp/server-card")).json()["remotes"][0]["url"]

    assert re.fullmatch(r"^(https?://[^\s]+|\{[a-zA-Z_][a-zA-Z0-9_]*\}[^\s]*)$", url), url


# ----------------------------- server card tools -----------------------------


async def test_the_card_lists_the_served_tools(monkeypatch):
    """A browser or crawler reading the card never speaks the protocol, so it needs the names."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    app = get_mcp_server(_docs_os())

    async with _mcp_client(app) as client:
        card = (await client.get("/mcp/server-card")).json()

    names = [entry["name"] for entry in card["tools"]]
    assert names == sorted(names, key=names.index)  # order preserved, no duplicates injected
    assert set(names) == {
        "get_agentos_config",
        "run_agent",
        "run_team",
        "run_workflow",
        "continue_run",
        "cancel_run",
        "get_sessions",
        "get_session_runs",
    }
    assert all(entry.get("description") for entry in card["tools"])


async def test_the_card_tools_match_tools_list(monkeypatch):
    """The card reads the same registry, so it cannot drift from the live surface."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    os = _docs_os()
    app = get_mcp_server(os)

    async with _mcp_client(app) as client:
        card = (await client.get("/mcp/server-card")).json()

    assert {entry["name"] for entry in card["tools"]} == await _tool_names(os)


async def test_the_card_follows_a_custom_tool_surface(monkeypatch):
    """default_tools=False plus custom tools: the card shows exactly what is served."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)

    @tool
    def search_docs(query: str) -> str:
        """Search the documentation."""
        return ""

    app = get_mcp_server(_docs_os(default_tools=False, tools=[search_docs]))

    async with _mcp_client(app) as client:
        card = (await client.get("/mcp/server-card")).json()

    assert [entry["name"] for entry in card["tools"]] == ["search_docs"]
    assert card["tools"][0]["description"] == "Search the documentation."


async def test_a_card_tool_description_is_published_whole(monkeypatch):
    """Tool descriptions are prompts for the calling model; a clipped one is worse than none."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)

    @tool
    def verbose(query: str) -> str:
        return ""

    verbose.description = "d" * 500
    app = get_mcp_server(_docs_os(default_tools=False, tools=[verbose]))

    async with _mcp_client(app) as client:
        card = (await client.get("/mcp/server-card")).json()

    assert card["tools"][0]["description"] == "d" * 500


async def test_the_card_tool_entries_match_the_tools_list_wire_format(monkeypatch):
    """A reader of the card gets what a connected client gets, inputSchema included."""
    monkeypatch.setattr(mcp_mod, "_mcp_server_is_open", lambda os: True)
    os = _docs_os()
    app = get_mcp_server(os)

    async with _mcp_client(app) as client:
        card = (await client.get("/mcp/server-card")).json()

    by_name = {entry["name"]: entry for entry in card["tools"]}
    async with Client(build_mcp_server(os)) as client:
        for served in await client.list_tools():
            entry = by_name[served.name]
            assert entry["description"] == served.description
            assert entry["inputSchema"] == served.input_schema
    # No internal transport metadata leaks into the published card.
    assert all("_meta" not in entry for entry in card["tools"])


# ----------------------------- argument schemas -----------------------------


async def test_every_builtin_argument_is_described():
    """A client renders per-argument descriptions and a model reads them; a bare type is not enough."""
    os = _docs_os()
    async with Client(build_mcp_server(os)) as client:
        served = {t.name: t for t in await client.list_tools()}
    assert set(served) >= set(mcp_mod._BUILTIN_TOOL_NAMES) - {"continue_run", "cancel_run"}
    for name, served_tool in served.items():
        for argument, spec in served_tool.input_schema.get("properties", {}).items():
            assert spec.get("description"), f"{name}.{argument} has no description"


async def test_exposed_component_arguments_are_described():
    os = AgentOS(
        name="Docs AgentOS",
        agents=[_agent()],
        mcp=MCPConfig(
            name="Agno Docs", default_tools=False, lifecycle_tools=True, tools=[_agent().as_tool(name="ask")]
        ),
    )
    async with Client(build_mcp_server(os)) as client:
        served = {t.name: t for t in await client.list_tools()}
    for name in ("ask", "continue_run", "cancel_run"):
        for argument, spec in served[name].input_schema["properties"].items():
            assert spec.get("description"), f"{name}.{argument} has no description"


async def test_get_sessions_page_bounds_are_in_the_schema_and_the_error():
    """REST declares limit >= 1; the tool must say so too, and reject with a message, not a bare code."""
    os = _docs_os()
    async with Client(build_mcp_server(os)) as client:
        schema = {t.name: t for t in await client.list_tools()}["get_sessions"].input_schema
        assert schema["properties"]["limit"]["minimum"] == 1
        assert schema["properties"]["page"]["minimum"] == 1
        for arguments in ({"limit": 0}, {"limit": -5}, {"page": 0}):
            result = await client.call_tool("get_sessions", arguments, raise_on_error=False)
            assert result.is_error, arguments
            text = "".join(getattr(block, "text", "") for block in result.content)
            assert "greater than or equal to 1" in text, (arguments, text)


async def test_continue_run_requires_the_session_id():
    """Continuation always needs the session; the schema must not present it as optional."""
    os = _docs_os()
    async with Client(build_mcp_server(os)) as client:
        served = {t.name: t for t in await client.list_tools()}
        # continue_run only rides along with an exposure or the lifecycle tag.
        if "continue_run" not in served:
            os = AgentOS(agents=[_agent()], mcp=MCPConfig(tools=[_agent().as_tool(name="ask")]))
    async with Client(build_mcp_server(os)) as client:
        schema = {t.name: t for t in await client.list_tools()}["continue_run"].input_schema
        assert "session_id" in schema["required"]
        assert "run_id" in schema["required"]


# ------------------------- tool run endpoint (HTTP) -------------------------
#
# The plain-HTTP tool surface an operator UI uses to test a tool without speaking the
# protocol. The contract it must hold: a tool that ran and failed is a 200 carrying
# ``isError``, and only a call that never happened is a 4xx.


def _echo_os(**mcp_kwargs) -> AgentOS:
    """An OS whose published tool runs without touching a db or a model."""

    def echo(text: str = "hi") -> str:
        """Returns what it was given."""
        return f"echo: {text}"

    return AgentOS(
        name="Echo AgentOS",
        agents=[_agent()],
        mcp=MCPConfig(tools=[echo], allowed_hosts=["example.com"], **mcp_kwargs),
    )


async def test_tool_run_endpoint_runs_a_tool_and_returns_its_result():
    app = get_mcp_server(_echo_os())
    async with _mcp_client(app) as client:
        response = await client.post("/mcp/server/tools/echo/run", json={"arguments": {"text": "there"}})

    assert response.status_code == 200
    body = response.json()
    assert body["isError"] is False
    # Both shapes are carried so a caller can show the text or the parsed payload.
    assert body["content"][0]["text"] == "echo: there"
    assert body["structuredContent"]["result"] == "echo: there"
    assert body["durationMs"] >= 0


async def test_tool_run_endpoint_can_be_switched_off():
    """A protocol-only deployment keeps one write path; the card is unaffected."""
    app = get_mcp_server(_echo_os(tool_run_endpoint=False))
    async with _mcp_client(app) as client:
        run = await client.post("/mcp/server/tools/echo/run", json={"arguments": {"text": "there"}})
        card = await client.get("/mcp/server-card")

    assert run.status_code == 404
    assert "echo: there" not in run.text
    assert card.status_code == 200


async def test_tool_run_endpoint_accepts_a_call_without_a_body():
    """A tool whose arguments are all optional is runnable without sending any."""
    app = get_mcp_server(_echo_os())
    async with _mcp_client(app) as client:
        response = await client.post("/mcp/server/tools/echo/run", json={})

    assert response.status_code == 200
    assert response.json()["isError"] is False


async def test_tool_run_endpoint_reports_a_failing_tool_as_a_result_not_an_error():
    """The tool ran; it just failed. That is a 200 with ``isError``, like ``tools/call``."""
    app = get_mcp_server(_docs_os())
    async with _mcp_client(app) as client:
        response = await client.post(
            "/mcp/server/tools/run_agent/run",
            json={"arguments": {"agent_id": "ghost", "message": "hi"}},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["isError"] is True
    assert "ghost" in "".join(block["text"] for block in body["content"])


async def test_tool_run_endpoint_reports_every_failure_in_one_shape():
    """A caller renders one thing whatever went wrong.

    The protocol groups "the tool failed" and "no such tool" into a single failure class, so
    every response here carries ``isError`` and ``content`` -- only the HTTP status separates
    a call that never happened from a tool that ran and failed.
    """
    app = get_mcp_server(_echo_os())
    async with _mcp_client(app) as client:
        failures = [
            await client.post("/mcp/server/tools/echo/run", json={"arguments": {"text": {"not": "a string"}}}),
            await client.post("/mcp/server/tools/nope/run", json={"arguments": {}}),
            await client.post("/mcp/server/tools/echo/run", content=b"not json"),
        ]

    for response in failures:
        body = response.json()
        assert body["isError"] is True, response.text
        assert body["content"][0]["type"] == "text", response.text
        assert body["content"][0]["text"], response.text
        # ``error`` names the class for a caller that wants to branch on it.
        assert isinstance(body["error"], str), response.text


async def test_tool_run_endpoint_rejects_an_unknown_tool():
    app = get_mcp_server(_docs_os())
    async with _mcp_client(app) as client:
        response = await client.post("/mcp/server/tools/not_a_tool/run", json={"arguments": {}})

    assert response.status_code == 404
    assert response.json()["error"] == "tool_not_found"


async def test_tool_run_endpoint_rejects_arguments_that_do_not_match_the_schema():
    app = get_mcp_server(_docs_os())
    async with _mcp_client(app) as client:
        response = await client.post("/mcp/server/tools/run_agent/run", json={"arguments": {"agent_id": "docs-agent"}})

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_arguments"


async def test_tool_run_endpoint_rejects_a_malformed_body():
    app = get_mcp_server(_docs_os())
    async with _mcp_client(app) as client:
        malformed = await client.post("/mcp/server/tools/get_agentos_config/run", content=b"not json")
        wrong_type = await client.post("/mcp/server/tools/get_agentos_config/run", json={"arguments": []})

    assert malformed.status_code == 400
    assert malformed.json()["error"] == "invalid_json"
    assert wrong_type.status_code == 400
    assert wrong_type.json()["error"] == "invalid_arguments"


async def test_tool_run_endpoint_runs_the_version_whose_schema_it_published():
    """The published schema and the executed tool must be the same version.

    ``list_tools`` returns every version of a tool. If the card publishes one version's
    input schema while ``call_tool`` resolves the name to another, a caller fills in the
    form correctly and the run fails -- or worse, silently does something else.
    """
    os = AgentOS(agents=[_agent()], mcp=MCPConfig(tools=[_agent().as_tool(name="ask")]))
    server = build_mcp_server(os)

    @server.tool(name="versioned", version="1")
    def _v1(only_in_v1: int) -> str:
        """First version."""
        return "v1 ran"

    @server.tool(name="versioned", version="2")
    def _v2(only_in_v2: str) -> str:
        """Second version."""
        return "v2 ran"

    published = (await mcp_mod._published_tools(server))["versioned"]
    schema_fields = set(published.to_mcp_tool().input_schema.get("properties", {}))

    # Whichever version is published, calling it with that schema's arguments must run it.
    arguments = {field: (1 if field == "only_in_v1" else "x") for field in schema_fields}
    result = await server.call_tool(
        "versioned", arguments, version=VersionSpec(eq=published.version) if published.version else None
    )

    expected = "v1 ran" if "only_in_v1" in schema_fields else "v2 ran"
    assert "".join(getattr(block, "text", "") for block in result.content) == expected
    # fastmcp resolves a bare name to its highest version, so the card must publish that one.
    assert published.version == "2"


async def test_tool_run_endpoint_only_serves_tools_this_server_publishes():
    """A tool scoped out of the surface is not runnable, even though it exists."""
    os = _docs_os(default_tools=True, exclude_tags={"session"})
    app = get_mcp_server(os)
    async with _mcp_client(app) as client:
        published = {tool["name"] for tool in (await client.get("/mcp/server-card")).json()["tools"]}
        response = await client.post("/mcp/server/tools/get_sessions/run", json={"arguments": {}})

    assert "get_sessions" not in published
    assert response.status_code == 404


async def test_tool_run_endpoint_times_out_a_tool_that_does_not_finish():
    async def _sleep() -> str:
        """Sleeps past the timeout."""
        await asyncio.sleep(30)
        return "done"

    os = AgentOS(agents=[_agent()], mcp=MCPConfig(tools=[_sleep], tool_run_timeout_seconds=0.05))
    app = get_mcp_server(os)
    async with _mcp_client(app, base_url="http://localhost") as client:
        response = await client.post("/mcp/server/tools/_sleep/run", json={"arguments": {}})

    assert response.status_code == 504
    assert response.json()["error"] == "timeout"


class _Tool:
    """A tool that outlives any budget and records how it ended.

    Unwinding takes a moment, as closing a model's HTTP stream does, so a handler can be
    cancelled while the tool is still cancelling.
    """

    def __init__(self) -> None:
        self.ended: Optional[str] = None

    async def run(self) -> str:
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            await asyncio.sleep(0.1)
            self.ended = "cancelled"
            raise
        self.ended = "finished"
        return "done"


async def test_tool_run_budget_cancels_the_tool_and_reports_a_timeout():
    tool = _Tool()
    with pytest.raises(asyncio.TimeoutError):
        await mcp_mod._call_within_the_budget(tool.run(), timeout_seconds=0.01)
    assert tool.ended == "cancelled"


async def test_tool_run_budget_propagates_the_handlers_own_cancellation():
    """A handler cancelled mid-call (a server shutting down) is cancelled, not timed out.

    Covers both windows: before the budget expires, and after it expired while the tool
    is still unwinding. The second is where ``work.cancelled()`` cannot tell whose
    cancellation arrived, because the tool was already cancelled by the budget.
    """
    for cancel_after, window in ((0.0, "before the budget expires"), (0.05, "while the tool unwinds")):
        tool = _Tool()
        handler = asyncio.ensure_future(mcp_mod._call_within_the_budget(tool.run(), timeout_seconds=0.01))
        await asyncio.sleep(cancel_after)
        handler.cancel()
        with pytest.raises(asyncio.CancelledError):
            await handler
        assert handler.cancelled(), window
        # Either way nobody will read the result, so the tool is stopped.
        await asyncio.sleep(0.2)
        assert tool.ended == "cancelled", window


async def test_tool_run_endpoint_does_not_claim_a_sibling_path():
    """``/mcp/servers`` shares a prefix with ``/mcp/server`` but is a different route.

    The plural is deliberately left free for the servers this OS connects to.
    """
    app = get_mcp_server(_docs_os())
    async with _mcp_client(app) as client:
        assert (await client.get("/mcp/servers")).status_code == 404
        assert (await client.get("/mcp/server/toolshed")).status_code == 404


async def test_tool_run_endpoint_refuses_an_unverified_bearer_token():
    """A bearer header is not evidence: the token must have been verified.

    fastmcp wraps only the ``/mcp`` transport route in RequireAuthMiddleware and
    ``MCPConfig.authorize`` is registered with ``only_path="/mcp"``, so neither runs for
    this custom route. Accepting any request that merely carries an Authorization header
    let a caller run every published tool with ``Bearer anything``.
    """
    from fastmcp.server.auth.providers.jwt import JWTVerifier

    def _ran() -> str:
        """Returns a marker."""
        return "ran"

    verifier = JWTVerifier(
        public_key="-----BEGIN PUBLIC KEY-----\nMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE"
        + ("A" * 64)
        + "\n-----END PUBLIC KEY-----",
        issuer="https://issuer.example",
        audience="test",
    )
    os = AgentOS(agents=[_agent()], mcp=MCPConfig(tools=[_ran]), mcp_auth=verifier)
    app = get_mcp_server(os)

    async with _mcp_client(app, base_url="http://localhost") as client:
        forged = await client.post(
            "/mcp/server/tools/_ran/run", json={"arguments": {}}, headers={"Authorization": "Bearer forged"}
        )
        anonymous = await client.post("/mcp/server/tools/_ran/run", json={"arguments": {}})

    for response in (forged, anonymous):
        assert response.status_code == 401, response.text
        assert response.json()["error"] == "unauthorized"
        assert "ran" not in response.text


async def test_tool_run_endpoint_accepts_an_mcp_auth_token_through_the_full_app():
    """A provider token that works on /mcp must work on the runner too.

    Exercised through ``get_app()`` rather than the MCP sub-app: the parent AuthMiddleware
    only exists on the full app, and it is what used to decode a provider-issued (RS256)
    token as an agno JWT (HS256) and reject it before the handler ran. A test built on the
    sub-app alone passes while the real deployment returns 401.
    """
    import time

    import jwt
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastmcp.server.auth.providers.jwt import JWTVerifier

    from agno.os.config import AuthorizationConfig

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    public_pem = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    issuer, audience = "https://issuer.example", "test-aud"

    def _token(**overrides) -> str:
        claims = {
            "sub": "alice",
            "iss": issuer,
            "aud": audience,
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
        }
        claims.update(overrides)
        return jwt.encode(claims, private_pem, algorithm="RS256")

    def _ran() -> str:
        """Returns a marker."""
        return "ran"

    os = AgentOS(
        agents=[_agent()],
        mcp=MCPConfig(tools=[_ran]),
        mcp_auth=JWTVerifier(public_key=public_pem, issuer=issuer, audience=audience),
        # The REST plane runs its own JWT scheme alongside the provider: this is the
        # combination that used to 401.
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=["x" * 40], algorithm="HS256"),
    )
    app = os.get_app()

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:

            async def _run(headers):
                return await client.post("/mcp/server/tools/_ran/run", json={"arguments": {}}, headers=headers)

            accepted = await _run({"Authorization": f"Bearer {_token()}"})
            forged = await _run({"Authorization": "Bearer not-a-token"})
            expired = await _run(
                {"Authorization": f"Bearer {_token(iat=int(time.time()) - 7200, exp=int(time.time()) - 3600)}"}
            )
            anonymous = await _run({})

    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["isError"] is False
    assert "ran" in accepted.text
    # Exempting the path from the parent middleware must not leave it open.
    for refused in (forged, expired, anonymous):
        assert refused.status_code == 401, refused.text
        assert "ran" not in refused.text


async def test_tool_run_endpoint_accepts_a_valid_mcp_auth_token():
    """The gate must admit a real token, not just refuse bad ones.

    A suite that only asserts 401 passes whether the route is correctly gated or simply
    broken, so this signs a token the configured verifier actually accepts. fastmcp's auth
    middleware wraps the whole MCP sub-app (it inspects the method and headers, never the
    path), so this custom route is verified upstream and ``_denied`` reads that verdict
    rather than re-verifying.
    """
    import time

    import jwt
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastmcp.server.auth.providers.jwt import JWTVerifier

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public_pem = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    issuer, audience = "https://issuer.example", "test-aud"

    def _token(**overrides) -> str:
        claims = {
            "sub": "alice",
            "iss": issuer,
            "aud": audience,
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
        }
        claims.update(overrides)
        return jwt.encode(claims, private_pem, algorithm="RS256")

    def _ran() -> str:
        """Returns a marker."""
        return "ran"

    os = AgentOS(
        agents=[_agent()],
        mcp=MCPConfig(tools=[_ran]),
        mcp_auth=JWTVerifier(public_key=public_pem, issuer=issuer, audience=audience),
    )
    app = get_mcp_server(os)

    async with _mcp_client(app, base_url="http://localhost") as client:

        async def _run(header: str):
            return await client.post(
                "/mcp/server/tools/_ran/run", json={"arguments": {}}, headers={"Authorization": header}
            )

        accepted = await _run(f"Bearer {_token()}")
        forged = await _run("Bearer not-a-token")
        expired = await _run(f"Bearer {_token(iat=int(time.time()) - 7200, exp=int(time.time()) - 3600)}")
        wrong_audience = await _run(f"Bearer {_token(aud='somewhere-else')}")

    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["isError"] is False
    assert "ran" in accepted.text
    for refused in (forged, expired, wrong_audience):
        assert refused.status_code == 401, refused.text
        assert "ran" not in refused.text


def _jwt_verifier():
    from fastmcp.server.auth.providers.jwt import JWTVerifier

    return JWTVerifier(
        public_key="-----BEGIN PUBLIC KEY-----\nMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE"
        + ("A" * 64)
        + "\n-----END PUBLIC KEY-----",
        issuer="https://issuer.example",
        audience="test",
    )


async def test_tool_run_endpoint_refuses_a_self_asserted_query_string_identity():
    """``?user_id=`` is a claim, not a credential.

    With ``user_isolation`` and no REST auth, NoAuthIdentityMiddleware copies the query
    param onto ``request.state.user_id`` for scoping. Treating that as a principal let an
    anonymous caller run any published tool.
    """

    def _ran() -> str:
        """Returns a marker."""
        return "ran"

    os = AgentOS(agents=[_agent()], mcp=MCPConfig(tools=[_ran]), mcp_auth=_jwt_verifier(), user_isolation=True)
    app = get_mcp_server(os)

    async with _mcp_client(app, base_url="http://localhost") as client:
        response = await client.post("/mcp/server/tools/_ran/run?user_id=attacker", json={"arguments": {}})

    assert response.status_code == 401, response.text
    assert response.json()["error"] == "unauthorized"
    assert "ran" not in response.text


async def test_tool_run_endpoint_does_not_double_apply_authorize():
    """``authorize`` must run once per request.

    Without ``mcp_auth`` the gate middleware is installed unscoped and already covers this
    route, so applying the predicate in the handler too would double-count an ``authorize``
    that audits or rate-limits.
    """
    calls: list = []

    def _authorize(user_id):
        calls.append(user_id)
        return True

    def _ran() -> str:
        """Returns a marker."""
        return "ran"

    os = AgentOS(
        agents=[_agent()],
        mcp=MCPConfig(tools=[_ran], authorize=_authorize),
        settings=AgnoAPISettings(os_security_key="k"),
    )
    app = os.get_app()

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
            response = await client.post(
                "/mcp/server/tools/_ran/run", json={"arguments": {}}, headers={"Authorization": "Bearer k"}
            )

    assert response.status_code == 200, response.text
    assert len(calls) == 1, f"authorize ran {len(calls)} times"


async def test_tool_run_endpoint_applies_the_authorize_predicate():
    """``MCPConfig.authorize`` guards this route too.

    Under ``mcp_auth`` the gate middleware is registered with ``only_path="/mcp"``, an exact
    match that never covers ``/mcp/server/tools/...``. A caller the predicate rejects must
    not be able to run tools here just because the transport is where the gate lives.
    """

    def _ran() -> str:
        """Returns a marker."""
        return "ran"

    os = AgentOS(
        agents=[_agent()],
        mcp=MCPConfig(tools=[_ran], authorize=lambda user_id: False),
        mcp_auth=_jwt_verifier(),
        user_isolation=True,
    )
    app = get_mcp_server(os)

    async with _mcp_client(app, base_url="http://localhost") as client:
        response = await client.post("/mcp/server/tools/_ran/run?user_id=x", json={"arguments": {}})

    assert response.status_code == 401, response.text
    assert "ran" not in response.text


def test_a_transport_path_may_not_sit_inside_another_paths_sub_routes():
    """Reserved sub-routes are a subtree, not one exact prefix.

    ``/mcp/server/tools`` sits under ``/mcp``'s ``/server`` just as ``/mcp/server`` does;
    an alias there would swallow requests meant for the transport.
    """
    for alias in ("/mcp/server", "/mcp/server/tools", "/mcp/server/tools/deeper", "/mcp/server-card"):
        with pytest.raises(ValueError, match="must not overlap"):
            MCPConfig(default_tools=True, path="/mcp", path_aliases=[alias])

    # A path that merely shares a prefix is not inside the subtree.
    MCPConfig(default_tools=True, path="/mcp/servertools")
    MCPConfig(default_tools=True, path="/mcp", path_aliases=["/legacy"])


def test_server_path_may_not_collide_with_a_transport_path():
    """One alias may not sit on another's ``/server`` subtree, which would shadow the runner."""
    with pytest.raises(ValueError, match="must not overlap"):
        MCPConfig(default_tools=True, path="/a", path_aliases=["/a/server"])


async def test_http_explicit_tool_results():
    from pydantic import BaseModel

    from agno.tools import ToolResult

    class Item(BaseModel):
        value: int

    @tool(output_schema=Item)
    def lookup(value: int) -> ToolResult:
        if value < 0:
            return ToolResult(content="No match", is_error=True)
        return ToolResult(content="Found", structured_content=Item(value=value))

    app = get_mcp_server(AgentOS(agents=[_agent()], mcp=MCPConfig(tools=[lookup], allowed_hosts=["example.com"])))
    async with _mcp_client(app) as client:
        for value in [-1, 1]:
            response = await client.post("/mcp/server/tools/lookup/run", json={"arguments": {"value": value}})
            assert response.status_code == 200
            body = response.json()
            assert body["isError"] is (value < 0)
            assert body.get("error") == ("tool_error" if value < 0 else None)
            assert body["content"][0]["text"] == ("No match" if value < 0 else "Found")
            assert body.get("structuredContent") == (None if value < 0 else {"value": value})
