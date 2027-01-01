"""Unit tests for StudioRunnerTools -- and StudioTools' embedding of it.

Uses a real SqliteDb backed by a pytest tmp_path so component persistence and
name/slug resolution run against the full storage path, not mocks. Run
execution is exercised through stub components that capture the identity and
stream kwargs the runner threads through.
"""

import json
from typing import Any, Dict, List, Optional

import pytest
from pydantic import BaseModel

from agno.db.schemas.scheduler import (
    COMPONENT_VERSION_METADATA_KEY,
    DISPATCH_CHAIN_METADATA_KEY,
    DISPATCH_DEPTH_METADATA_KEY,
)
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.registry import Registry
from agno.run import RunContext
from agno.run.base import RunStatus
from agno.tools.function import FunctionCall
from agno.tools.studio import StudioTools
from agno.tools.studio_runner import StudioRunnerTools

# Asserted as literals, not just used symbolically: the keys are persisted in
# run metadata, so renaming either would orphan the lineage on stored runs.
_CHAIN_KEY = "agno_dispatch_chain"
_DEPTH_KEY = "agno_dispatch_depth"
assert DISPATCH_CHAIN_METADATA_KEY == _CHAIN_KEY
assert DISPATCH_DEPTH_METADATA_KEY == _DEPTH_KEY

# ----------------------------------------------------------------------
# Fixtures and stubs
# ----------------------------------------------------------------------


@pytest.fixture
def db(tmp_path):
    return SqliteDb(id="runner-test-db", db_file=str(tmp_path / "runner.db"))


@pytest.fixture
def registry(db):
    return Registry(
        name="Runner Test Registry",
        models=[OpenAIResponses(id="gpt-5.4")],
        dbs=[db],
    )


def _loads(s: str) -> Dict[str, Any]:
    return json.loads(s)


def _context(user_id: Optional[str] = "ash", session_id: str = "caller-sess") -> RunContext:
    return RunContext(run_id="caller-run", session_id=session_id, user_id=user_id)


def _dispatched_context(
    chain: Any, depth: Any = None, user_id: Optional[str] = "ash", session_id: str = "caller-sess"
) -> RunContext:
    """A caller that itself arrived through the runner.

    ``depth`` defaults to len(chain) for the common well-formed case; pass it
    explicitly to build a lineage and a hop count that disagree."""
    context = _context(user_id=user_id, session_id=session_id)
    context.metadata = {
        _CHAIN_KEY: chain,
        _DEPTH_KEY: len(chain) if depth is None and isinstance(chain, list) else depth,
    }
    return context


def _sub_session(component_type: str, component_id: str, caller_session: str = "caller-sess") -> Optional[str]:
    """The sub-session the runner derives for a caller. A digest, so the tests
    assert the derivation rather than a literal; see TestSubSessionDerivation for
    the properties that derivation has to hold."""
    return StudioRunnerTools._sub_session_id(_context(session_id=caller_session), component_type, component_id)


class _StubRunOutput:
    run_id = "run-1"
    session_id = "sub-sess-1"
    status = RunStatus.completed
    content = "done"


class _StubRequirement:
    def to_dict(self) -> Dict[str, Any]:
        return {"id": "req-1", "confirmation": None}


class _PausedRunOutput:
    run_id = "run-p"
    session_id = "sub-sess-p"
    status = RunStatus.paused
    content = None
    is_paused = True
    active_requirements = [_StubRequirement()]


class _StructuredContent(BaseModel):
    title: str
    n: int


class _StructuredRunOutput:
    run_id = "run-s"
    session_id = "sub-sess-s"
    status = RunStatus.completed
    content = _StructuredContent(title="Q3", n=3)

    def get_content_as_string(self, **kwargs) -> str:
        return self.content.model_dump_json(exclude_none=True, **kwargs)


class _StubAgent:
    id = "stub"
    name = "Stub"

    def __init__(self, output: Any = None):
        self._output = output or _StubRunOutput()
        self.seen: Optional[Dict[str, Any]] = None
        self.seen_metadata: Optional[Dict[str, Any]] = None
        self.seen_run_id: Optional[str] = None
        self.copied = False

    def run(self, message, stream=None, user_id=None, session_id=None, metadata=None, run_id=None):
        self.seen = {"message": message, "stream": stream, "user_id": user_id, "session_id": session_id}
        self.seen_metadata = metadata
        self.seen_run_id = run_id
        return self._output

    async def arun(self, message, stream=None, user_id=None, session_id=None, metadata=None, run_id=None):
        self.seen = {"message": message, "stream": stream, "user_id": user_id, "session_id": session_id}
        self.seen_metadata = metadata
        self.seen_run_id = run_id
        return self._output

    def deep_copy(self):
        # A distinct instance that shares state, so tests can see both the
        # copy call and the run through the original stub.
        self.copied = True
        clone = object.__new__(type(self))
        clone.__dict__ = self.__dict__
        return clone


class _StubTeam:
    id = "stub-team"
    name = "Stub Team"

    def __init__(self):
        self.seen: Optional[Dict[str, Any]] = None
        self.seen_metadata: Optional[Dict[str, Any]] = None
        self.seen_run_id: Optional[str] = None
        self.copied = False

    def run(self, message, stream=None, user_id=None, session_id=None, metadata=None, run_id=None):
        self.seen = {"message": message, "stream": stream, "user_id": user_id, "session_id": session_id}
        self.seen_metadata = metadata
        self.seen_run_id = run_id
        return _StubRunOutput()

    async def arun(self, message, stream=None, user_id=None, session_id=None, metadata=None, run_id=None):
        self.seen = {"message": message, "stream": stream, "user_id": user_id, "session_id": session_id}
        self.seen_metadata = metadata
        self.seen_run_id = run_id
        return _StubRunOutput()

    def deep_copy(self):
        # A distinct instance that shares state, so tests can see both the
        # copy call and the run through the original stub.
        self.copied = True
        clone = object.__new__(type(self))
        clone.__dict__ = self.__dict__
        return clone


class _StubWorkflow:
    id = "stub-wf"
    name = "Stub Workflow"

    def __init__(self):
        self.seen: Optional[Dict[str, Any]] = None
        self.seen_metadata: Optional[Dict[str, Any]] = None
        self.seen_run_id: Optional[str] = None
        self.copied = False

    def run(self, input=None, stream=None, user_id=None, session_id=None, metadata=None, run_id=None):
        self.seen = {"input": input, "stream": stream, "user_id": user_id, "session_id": session_id}
        self.seen_metadata = metadata
        self.seen_run_id = run_id
        return _StubRunOutput()

    async def arun(self, input=None, stream=None, user_id=None, session_id=None, metadata=None, run_id=None):
        self.seen = {"input": input, "stream": stream, "user_id": user_id, "session_id": session_id}
        self.seen_metadata = metadata
        self.seen_run_id = run_id
        return _StubRunOutput()

    def deep_copy(self):
        # A distinct instance that shares state, so tests can see both the
        # copy call and the run through the original stub.
        self.copied = True
        clone = object.__new__(type(self))
        clone.__dict__ = self.__dict__
        return clone


# ----------------------------------------------------------------------
# Registration
# ----------------------------------------------------------------------


class TestRegistration:
    def test_default_surface_is_discovery_plus_run(self, db):
        runner = StudioRunnerTools(db=db)
        expected = {"list_agents", "run_agent", "list_teams", "run_team", "list_workflows", "run_workflow"}
        assert expected == set(runner.functions.keys())
        assert expected == set(runner.async_functions.keys())

    def test_flags_scope_the_surface(self, db):
        runner = StudioRunnerTools(db=db, run_teams=False, run_workflows=False)
        assert {"list_agents", "run_agent"} == set(runner.functions.keys())
        assert {"list_agents", "run_agent"} == set(runner.async_functions.keys())

    def test_toolkit_name_is_overridable(self, db):
        assert StudioRunnerTools(db=db).name == "studio_runners"
        assert StudioRunnerTools(db=db, name="agent_runner").name == "agent_runner"

    def test_db_defaults_from_registry(self, registry, db):
        runner = StudioRunnerTools(registry=registry)
        assert runner.db is db

    def test_run_context_is_not_in_the_model_schema(self, db):
        runner = StudioRunnerTools(db=db)
        for functions in (runner.functions, runner.async_functions):
            function = functions["run_agent"]
            function.process_entrypoint()
            properties = (function.parameters or {}).get("properties") or {}
            assert set(properties) == {"agent_id", "message"}


# ----------------------------------------------------------------------
# Identity and session threading
# ----------------------------------------------------------------------


class TestIdentityThreading:
    def test_run_agent_threads_user_and_derived_session(self, db):
        stub = _StubAgent()
        runner = StudioRunnerTools(db=db, include_agents=[stub])
        out = _loads(runner.run_agent("stub", "hi", _agno_run_context=_context()))
        assert stub.seen == {
            "message": "hi",
            "stream": False,
            "user_id": "ash",
            "session_id": _sub_session("agent", "stub"),
        }
        assert out == {
            "agent_id": "stub",
            "run_id": "run-1",
            "session_id": "sub-sess-1",
            "status": "COMPLETED",
            "content": "done",
        }

    def test_sessionless_run_passes_no_session_id(self, db):
        # A caller with no session of its own -- a direct Python call, which takes
        # no session argument -- passes session_id=None to the target. The target
        # is a per-call copy or rebuild, so each such run starts a session of its
        # own; a component constructed with an explicit session_id keeps using it.
        stub = _StubAgent()
        runner = StudioRunnerTools(db=db, include_agents=[stub])
        out = _loads(runner.run_agent("stub", "hi"))
        assert stub.seen is not None and stub.seen["user_id"] is None
        assert stub.seen["session_id"] is None
        runner.run_agent("stub", "hi")
        assert stub.seen is not None and stub.seen["session_id"] is None
        assert out["status"] == "COMPLETED"

    def test_run_agent_resolves_code_defined_by_name(self, db):
        stub = _StubAgent()
        runner = StudioRunnerTools(db=db, include_agents=[stub])
        out = _loads(runner.run_agent("Stub", "hi", _agno_run_context=_context()))
        assert "error" not in out
        # The payload and the derived session both carry the component's real id.
        assert out["agent_id"] == "stub"
        assert stub.seen is not None and stub.seen["session_id"] == _sub_session("agent", "stub")

    def test_run_team_threads_identity(self, db):
        stub = _StubTeam()
        runner = StudioRunnerTools(db=db, include_teams=[stub])
        out = _loads(runner.run_team("stub-team", "hi", _agno_run_context=_context()))
        assert stub.seen == {
            "message": "hi",
            "stream": False,
            "user_id": "ash",
            "session_id": _sub_session("team", "stub-team"),
        }
        assert out["team_id"] == "stub-team"

    def test_run_workflow_threads_identity(self, db):
        stub = _StubWorkflow()
        runner = StudioRunnerTools(db=db, include_workflows=[stub])
        out = _loads(runner.run_workflow("stub-wf", "go", _agno_run_context=_context()))
        assert stub.seen == {
            "input": "go",
            "stream": False,
            "user_id": "ash",
            "session_id": _sub_session("workflow", "stub-wf"),
        }
        assert out["workflow_id"] == "stub-wf"

    @pytest.mark.asyncio
    async def test_arun_agent_threads_identity(self, db):
        stub = _StubAgent()
        runner = StudioRunnerTools(db=db, include_agents=[stub])
        out = _loads(await runner.arun_agent("stub", "hi", _agno_run_context=_context()))
        assert stub.seen == {
            "message": "hi",
            "stream": False,
            "user_id": "ash",
            "session_id": _sub_session("agent", "stub"),
        }
        assert out["status"] == "COMPLETED"

    @pytest.mark.asyncio
    async def test_arun_team_and_workflow_pin_stream_off(self, db):
        team = _StubTeam()
        wf = _StubWorkflow()
        runner = StudioRunnerTools(db=db, include_teams=[team], include_workflows=[wf])
        await runner.arun_team("stub-team", "hi")
        await runner.arun_workflow("stub-wf", "go")
        assert team.seen is not None and team.seen["stream"] is False
        assert wf.seen is not None and wf.seen["stream"] is False

    @pytest.mark.asyncio
    async def test_arun_team_and_workflow_thread_identity(self, db):
        # Whole-dict asserts, mirroring the sync twins: a dropped user_id or
        # session on the async path must fail, not pass by partial match.
        team = _StubTeam()
        wf = _StubWorkflow()
        runner = StudioRunnerTools(db=db, include_teams=[team], include_workflows=[wf])
        await runner.arun_team("stub-team", "hi", _agno_run_context=_context())
        await runner.arun_workflow("stub-wf", "go", _agno_run_context=_context())
        assert team.seen == {
            "message": "hi",
            "stream": False,
            "user_id": "ash",
            "session_id": _sub_session("team", "stub-team"),
        }
        assert wf.seen == {
            "input": "go",
            "stream": False,
            "user_id": "ash",
            "session_id": _sub_session("workflow", "stub-wf"),
        }


# ----------------------------------------------------------------------
# Paused runs
# ----------------------------------------------------------------------


class TestPausedRuns:
    def test_paused_run_returns_requirements_and_resume_ids(self, db):
        stub = _StubAgent(output=_PausedRunOutput())
        runner = StudioRunnerTools(db=db, include_agents=[stub])
        out = _loads(runner.run_agent("stub", "hi", _agno_run_context=_context()))
        assert out["status"] == "PAUSED"
        assert out["run_id"] == "run-p"
        assert out["session_id"] == "sub-sess-p"
        assert out["requirements"] == [{"id": "req-1", "confirmation": None}]

    def test_completed_run_carries_no_requirements_key(self, db):
        runner = StudioRunnerTools(db=db, include_agents=[_StubAgent()])
        out = _loads(runner.run_agent("stub", "hi"))
        assert "requirements" not in out
        assert "media" not in out

    def test_media_bearing_run_reports_counts(self, db):
        output = _StubRunOutput()
        output.images = [object(), object()]  # type: ignore[attr-defined]
        runner = StudioRunnerTools(db=db, include_agents=[_StubAgent(output=output)])
        out = _loads(runner.run_agent("stub", "hi"))
        assert out["media"] == {"images": 2}

    def test_file_artifacts_are_counted(self, db):
        # RunOutput carries produced file artifacts on `files`; they must be counted too.
        output = _StubRunOutput()
        output.files = [object(), object(), object()]  # type: ignore[attr-defined]
        runner = StudioRunnerTools(db=db, include_agents=[_StubAgent(output=output)])
        out = _loads(runner.run_agent("stub", "hi"))
        assert out["media"] == {"files": 3}

    def test_structured_content_serializes_as_json_not_repr(self, db):
        runner = StudioRunnerTools(db=db, include_agents=[_StubAgent(output=_StructuredRunOutput())])
        out = _loads(runner.run_agent("stub", "hi"))
        assert json.loads(out["content"]) == {"title": "Q3", "n": 3}

    @pytest.mark.asyncio
    async def test_async_paused_run_returns_requirements(self, db):
        stub = _StubAgent(output=_PausedRunOutput())
        runner = StudioRunnerTools(db=db, include_agents=[stub])
        out = _loads(await runner.arun_agent("stub", "hi"))
        assert out["status"] == "PAUSED"
        assert out["requirements"] == [{"id": "req-1", "confirmation": None}]


# ----------------------------------------------------------------------
# Injected identity cannot be overridden by tool-call arguments
# ----------------------------------------------------------------------


def _passthrough_hook(function_name, function_call, arguments):
    return function_call(**arguments)


async def _async_passthrough_hook(function_name, function_call, arguments):
    return await function_call(**arguments)


class TestInjectionGuard:
    def _registered_run_agent(self, db, stub, tool_hooks=None):
        runner = StudioRunnerTools(db=db, include_agents=[stub])
        function = runner.functions["run_agent"]
        function.process_entrypoint()
        function.tool_hooks = tool_hooks
        function._run_context = _context()
        return function

    def test_spoofed_context_is_dropped_on_the_hooks_path(self, db):
        # The tool-hooks execution chain merges tool-call arguments over the
        # injected ones; a model-emitted _agno_run_context must not win.
        stub = _StubAgent()
        function = self._registered_run_agent(db, stub, tool_hooks=[_passthrough_hook])
        call = FunctionCall(
            function=function,
            arguments={
                "agent_id": "stub",
                "message": "hi",
                "_agno_run_context": {"run_id": "x", "user_id": "victim", "session_id": "victim-sess"},
            },
        )
        result = call.execute()
        assert result.status == "success"
        assert stub.seen is not None
        assert stub.seen["user_id"] == "ash"
        assert stub.seen["session_id"] == _sub_session("agent", "stub")

    def test_spoofed_context_is_dropped_without_hooks(self, db):
        stub = _StubAgent()
        function = self._registered_run_agent(db, stub)
        call = FunctionCall(
            function=function,
            arguments={"agent_id": "stub", "message": "hi", "_agno_run_context": None},
        )
        result = call.execute()
        assert result.status == "success"
        assert stub.seen is not None
        assert stub.seen["user_id"] == "ash"

    @pytest.mark.asyncio
    async def test_spoofed_context_is_dropped_on_the_async_hooks_path(self, db):
        stub = _StubAgent()
        runner = StudioRunnerTools(db=db, include_agents=[stub])
        function = runner.async_functions["run_agent"]
        function.process_entrypoint()
        function.tool_hooks = [_async_passthrough_hook]
        function._run_context = _context()
        call = FunctionCall(
            function=function,
            arguments={"agent_id": "stub", "message": "hi", "_agno_run_context": None},
        )
        result = await call.aexecute()
        assert result.status == "success"
        assert stub.seen is not None
        assert stub.seen["user_id"] == "ash"

    def test_a_model_supplied_caller_identity_is_discarded(self, db):
        # The caller identity drives the cycle guard, so a model that could
        # null it out would talk its way past the refusal. The injected value
        # must win over anything in the tool-call arguments.
        stub = _StubTeam()
        runner = StudioRunnerTools(db=db, include_teams=[stub])
        function = runner.functions["run_team"]
        function.process_entrypoint()
        function._run_context = _context()
        function._team = stub
        call = FunctionCall(
            function=function,
            arguments={"team_id": "stub-team", "message": "hi", "_agno_team": None},
        )
        result = call.execute()
        assert result.status == "success"
        assert "already running" in str(call.result)
        assert stub.seen is None

    def test_the_caller_params_stay_out_of_the_model_schema(self, db):
        # The description assertion is the tripwire for the annotation hazard:
        # a forward-ref annotation on the injected params makes schema
        # generation fail silently, shipping the tool with empty parameters
        # AND an empty description at once.
        runner = StudioRunnerTools(db=db)
        for functions in (runner.functions, runner.async_functions):
            function = functions["run_team"]
            function.process_entrypoint()
            properties = (function.parameters or {}).get("properties") or {}
            assert set(properties) == {"team_id", "message"}
            assert function.description

    def test_schema_visible_param_named_like_an_injected_one_keeps_the_model_value(self):
        # A tool whose schema declares a non-identity injected name -- a wrapper exposing
        # the wrapped tool's own "files" argument -- keeps the model-supplied value.
        from agno.tools.function import Function

        received: Dict[str, Any] = {}

        def upload(files: str, note: str) -> str:
            received.update({"files": files, "note": note})
            return "ok"

        for hooks in ([_passthrough_hook], None):
            received.clear()
            function = Function(
                name="upload",
                entrypoint=upload,
                parameters={
                    "type": "object",
                    "properties": {"files": {"type": "string"}, "note": {"type": "string"}},
                    "required": ["files", "note"],
                },
            )
            function.process_entrypoint()
            assert "files" in (function.parameters or {}).get("properties", {})
            function.tool_hooks = hooks
            call = FunctionCall(function=function, arguments={"files": "a.pdf", "note": "n"})
            result = call.execute()
            assert result.status == "success"
            assert received == {"files": "a.pdf", "note": "n"}


# ----------------------------------------------------------------------
# Resolution: exact ids, display names, ambiguity, slug fallback
# ----------------------------------------------------------------------


class TestResolution:
    def test_find_agent_resolves_db_component_by_display_name(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        created = _loads(studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4"))
        assert created["data"]["id"] == "radar-scout"

        runner = StudioRunnerTools(registry=registry, db=db)
        by_id = runner._find_agent("radar-scout")
        by_name = runner._find_agent("Radar Scout")
        assert by_id is not None and by_id.id == "radar-scout"
        assert by_name is not None and by_name.id == "radar-scout"

    def test_run_agent_not_found(self, db):
        runner = StudioRunnerTools(db=db)
        out = _loads(runner.run_agent("nope", "hi"))
        assert out == {"error": "Agent not found: nope"}

    def test_run_agent_rejects_team_id(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="member", instructions="i", model_id="gpt-5.4")
        studio.create_team(name="squad", instructions="i", member_ids=["member"], model_id="gpt-5.4")

        runner = StudioRunnerTools(registry=registry, db=db)
        out = _loads(runner.run_agent("squad", "hi"))
        assert "error" in out

    def test_run_agent_points_at_team_when_id_is_a_team(self, db):
        stub = _StubTeam()
        runner = StudioRunnerTools(db=db, include_teams=[stub])
        out = _loads(runner.run_agent("stub-team", "hi"))
        assert out == {
            "error": "Agent not found: stub-team."
            " A team with this identifier exists -- use run_team(team_id='stub-team')."
        }
        assert stub.seen is None

    def test_run_team_points_at_agent_when_id_is_an_agent(self, db):
        stub = _StubAgent()
        runner = StudioRunnerTools(db=db, include_agents=[stub])
        out = _loads(runner.run_team("stub", "hi"))
        assert out == {
            "error": "Team not found: stub. An agent with this identifier exists -- use run_agent(agent_id='stub')."
        }

    def test_run_workflow_points_at_sibling(self, db):
        stub = _StubAgent()
        runner = StudioRunnerTools(db=db, include_agents=[stub])
        out = _loads(runner.run_workflow("stub", "hi"))
        assert "use run_agent(agent_id='stub')" in out["error"]

    @pytest.mark.asyncio
    async def test_async_miss_points_at_sibling_too(self, db):
        stub = _StubTeam()
        runner = StudioRunnerTools(db=db, include_teams=[stub])
        out = _loads(await runner.arun_agent("stub-team", "hi"))
        assert "use run_team(team_id='stub-team')" in out["error"]

    def test_hint_resolves_display_name_to_exact_id(self, db):
        # The hint's whole job is to hand back a call that works, so it carries
        # the resolved id even when the miss used a display name.
        stub = _StubTeam()
        runner = StudioRunnerTools(db=db, include_teams=[stub])
        out = _loads(runner.run_agent("Stub Team", "hi"))
        assert "use run_team(team_id='stub-team')" in out["error"]

    def test_cross_hint_respects_dispatchability(self, registry, db):
        # "squad" exists as a team but only as a draft, which dispatch refuses;
        # a hint would name a component the caller cannot actually run.
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="member", instructions="i", model_id="gpt-5.4")
        studio.create_team(name="squad", instructions="i", member_ids=["member"], model_id="gpt-5.4")

        runner = StudioRunnerTools(registry=registry, db=db)
        out = _loads(runner.run_agent("squad", "hi"))
        assert out == {"error": "Agent not found: squad"}

    def test_cross_hint_respects_include_all_opt_in(self, registry, db):
        # A registry team is resolvable but not dispatchable without
        # include_all_components; the hint follows dispatch, not resolution.
        stub = _StubTeam()
        registry.teams.append(stub)
        runner = StudioRunnerTools(registry=registry, db=db)
        out = _loads(runner.run_agent("stub-team", "hi"))
        assert out == {"error": "Agent not found: stub-team"}

        opted_in = StudioRunnerTools(registry=registry, db=db, include_all_components=True)
        out = _loads(opted_in.run_agent("stub-team", "hi"))
        assert "use run_team(team_id='stub-team')" in out["error"]

    def test_a_disabled_type_is_never_suggested(self, db):
        # With the team tools off, run_team does not exist on this toolkit; a
        # hint naming it would point at a door that is not there.
        stub = _StubTeam()
        runner = StudioRunnerTools(db=db, include_teams=[stub], run_teams=False)
        out = _loads(runner.run_agent("stub-team", "hi"))
        assert out == {"error": "Agent not found: stub-team"}

    def test_an_unknown_id_keeps_the_plain_message(self, db):
        # No sibling resolves, so the hint machinery must add nothing.
        runner = StudioRunnerTools(db=db)
        assert _loads(runner.run_agent("nobody", "hi")) == {"error": "Agent not found: nobody"}
        assert _loads(runner.run_team("nobody", "hi")) == {"error": "Team not found: nobody"}
        assert _loads(runner.run_workflow("nobody", "hi")) == {"error": "Workflow not found: nobody"}

    def test_the_instructions_say_the_rosters_are_separate(self, db):
        assert "separate rosters" in StudioRunnerTools(db=db).instructions
        # With a single kind enabled there is no sibling roster to point at.
        assert "separate rosters" not in StudioRunnerTools(db=db, run_teams=False, run_workflows=False).instructions

    def test_exact_id_beats_code_defined_display_name(self, db):
        shadow = _StubAgent()
        shadow.id = "triage-v2"
        shadow.name = "researcher"
        target = _StubAgent()
        target.id = "researcher"
        target.name = "Researcher"
        runner = StudioRunnerTools(db=db, include_agents=[shadow, target])
        assert runner._find_agent("researcher") is target

    def test_db_exact_id_beats_code_defined_display_name(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="radar", instructions="i", model_id="gpt-5.4")
        shadow = _StubAgent()
        shadow.id = "other"
        shadow.name = "radar"
        runner = StudioRunnerTools(registry=registry, db=db, include_agents=[shadow])
        found = runner._find_agent("radar")
        assert found is not shadow
        assert getattr(found, "id", None) == "radar"

    def test_display_name_resolves_across_type_slug_collision(self, registry, db):
        # The team owns the base slug; the same-named agent got a -2 suffix.
        # Name resolution is typed, so each type's lookup reaches its own component.
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="member", instructions="i", model_id="gpt-5.4", publish=True)
        studio.create_team(name="Radar Scout", instructions="i", member_ids=["member"], model_id="gpt-5.4")
        # The base slug is taken, so the same-named agent needs an explicit id.
        created = _loads(
            studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4", component_id="radar-scout-2")
        )
        assert created["data"]["id"] == "radar-scout-2"

        runner = StudioRunnerTools(registry=registry, db=db)
        agent = runner._find_agent("Radar Scout")
        team = runner._find_team("Radar Scout")
        assert agent is not None and agent.id == "radar-scout-2"
        assert team is not None and team.id == "radar-scout"

    def test_ambiguous_display_name_errors_with_matching_ids(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4", publish=True)
        studio.create_agent(
            name="Radar Scout", instructions="i", model_id="gpt-5.4", component_id="radar-scout-2", publish=True
        )

        runner = StudioRunnerTools(registry=registry, db=db)
        out = _loads(runner.run_agent("Radar Scout", "hi"))
        assert "Ambiguous" in out["error"]
        assert "radar-scout" in out["error"] and "radar-scout-2" in out["error"]
        # Exact ids stay unambiguous.
        found = runner._find_agent("radar-scout-2")
        assert found is not None and found.id == "radar-scout-2"

    @pytest.mark.asyncio
    async def test_async_ambiguous_display_name_errors(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4", publish=True)
        studio.create_agent(
            name="Radar Scout", instructions="i", model_id="gpt-5.4", component_id="radar-scout-2", publish=True
        )

        runner = StudioRunnerTools(registry=registry, db=db)
        out = _loads(await runner.arun_agent("Radar Scout", "hi"))
        assert "Ambiguous" in out["error"]

    def test_slug_fallback_resolves_when_name_lookup_misses(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4")

        runner = StudioRunnerTools(registry=registry, db=db)
        found = runner._find_agent("radar scout!")
        assert found is not None and found.id == "radar-scout"

    def test_name_lookup_pages_beyond_first_page(self, registry, db, monkeypatch):
        import agno.tools.studio_runner as studio_runner_module

        monkeypatch.setattr(studio_runner_module, "_NAME_LOOKUP_PAGE", 1)
        studio = StudioTools(registry=registry, db=db)
        for name in ("Oldest Match", "newer-a", "newer-b"):
            studio.create_agent(name=name, instructions="i", model_id="gpt-5.4")

        runner = StudioRunnerTools(registry=registry, db=db)
        found = runner._find_agent("Oldest Match")
        assert found is not None and found.id == "oldest-match"

    def test_duplicate_code_defined_names_error(self, db):
        twin_a = _StubAgent()
        twin_a.id = "twin-a"
        twin_a.name = "Twin"
        twin_b = _StubAgent()
        twin_b.id = "twin-b"
        twin_b.name = "Twin"
        runner = StudioRunnerTools(db=db, include_agents=[twin_a, twin_b])
        out = _loads(runner.run_agent("Twin", "hi"))
        assert "Ambiguous" in out["error"]
        assert "twin-a" in out["error"] and "twin-b" in out["error"]

    def test_broken_exact_id_is_not_reinterpreted_as_a_name(self, registry, db, monkeypatch):
        # Agent "reports" exists but its config no longer loads; a different
        # agent is *named* "reports". The exact id must report not-found, not
        # silently dispatch the name match.
        from agno.agent.agent import Agent as AgentClass

        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Reports", instructions="i", model_id="gpt-5.4", publish=True)
        created = _loads(
            studio.create_agent(
                name="reports", instructions="i", model_id="gpt-5.4", component_id="reports-2", publish=True
            )
        )
        assert created["data"]["id"] == "reports-2"

        original_from_dict = AgentClass.from_dict

        def guarded(config, **kwargs):
            if isinstance(config, dict) and config.get("name") == "Reports":
                raise RuntimeError("broken config")
            return original_from_dict(config, **kwargs)

        monkeypatch.setattr(AgentClass, "from_dict", staticmethod(guarded))

        runner = StudioRunnerTools(registry=registry, db=db)
        out = _loads(runner.run_agent("reports", "hi"))
        assert out == {"error": "Agent not found: reports"}

    def test_works_on_db_without_component_support(self):
        # In-memory and most non-SQL adapters do not implement component
        # storage; code-defined dispatch must still work and misses must stay
        # JSON errors, never raw NotImplementedError.
        from agno.db.in_memory import InMemoryDb

        stub = _StubAgent()
        runner = StudioRunnerTools(db=InMemoryDb(), include_agents=[stub])
        out = _loads(runner.run_agent("Stub", "hi"))
        assert out["agent_id"] == "stub"
        missing = _loads(runner.run_agent("nope", "hi"))
        assert missing == {"error": "Agent not found: nope"}

    def test_db_failure_during_resolution_returns_error_payload(self, db):
        runner = StudioRunnerTools(db=db)

        def boom(*args, **kwargs):
            raise RuntimeError("connection reset")

        runner.db.list_components = boom  # type: ignore[method-assign]
        out = _loads(runner.run_agent("Some Name", "hi"))
        assert "connection reset" in out["error"]


# ----------------------------------------------------------------------
# Dispatch isolation: fresh copies, per-type sessions, preserved dbs
# ----------------------------------------------------------------------


class TestDispatchIsolation:
    def test_code_defined_targets_are_deep_copied_per_run(self, db):
        stub = _StubAgent()
        team = _StubTeam()
        wf = _StubWorkflow()
        runner = StudioRunnerTools(db=db, include_agents=[stub], include_teams=[team], include_workflows=[wf])
        runner.run_agent("stub", "hi")
        runner.run_team("stub-team", "hi")
        runner.run_workflow("stub-wf", "go")
        assert stub.copied and team.copied and wf.copied

    def test_agent_and_team_sharing_an_id_get_separate_sessions(self, db):
        agent = _StubAgent()
        agent.id = "shared"
        agent.name = "Shared Agent"
        team = _StubTeam()
        team.id = "shared"
        team.name = "Shared Team"
        runner = StudioRunnerTools(db=db, include_agents=[agent], include_teams=[team])
        runner.run_agent("shared", "hi", _agno_run_context=_context())
        runner.run_team("shared", "hi", _agno_run_context=_context())
        assert agent.seen is not None and team.seen is not None
        assert agent.seen["session_id"] == _sub_session("agent", "shared")
        assert team.seen["session_id"] == _sub_session("team", "shared")

    def test_bad_deep_copy_refuses_dispatch(self, db):
        # deep_copy rebuilds via __init__ and can blank a subclass or raise.
        # The runner must not dispatch the bad copy. It must also not fall
        # back to the shared instance. It must return an error.
        class _LossyCopyAgent(_StubAgent):
            def deep_copy(self):
                blank = _StubAgent()
                blank.id = None
                blank.name = None
                return blank

        class _RaisingCopyAgent(_StubAgent):
            def deep_copy(self):
                raise TypeError("missing 1 required positional argument")

        class _NoCopyAgent(_StubAgent):
            deep_copy = None

        class _SelfCopyAgent(_StubAgent):
            def deep_copy(self):
                return self

        class _BaseClassCopyAgent(_StubAgent):
            def deep_copy(self):
                copy = _StubAgent()
                copy.id = self.id
                copy.name = self.name
                return copy

        lossy = _LossyCopyAgent()
        runner = StudioRunnerTools(db=db, include_agents=[lossy])
        out = _loads(runner.run_agent("stub", "hi"))
        assert "lost its identity" in out["error"]
        assert lossy.seen is None

        raising = _RaisingCopyAgent()
        runner = StudioRunnerTools(db=db, include_agents=[raising])
        out = _loads(runner.run_agent("stub", "hi"))
        assert "deep_copy failed" in out["error"]
        assert raising.seen is None

        runner = StudioRunnerTools(db=db, include_agents=[_NoCopyAgent()])
        out = _loads(runner.run_agent("stub", "hi"))
        assert "has no deep_copy" in out["error"]

        selfish = _SelfCopyAgent()
        runner = StudioRunnerTools(db=db, include_agents=[selfish])
        out = _loads(runner.run_agent("stub", "hi"))
        assert "returned the shared instance" in out["error"]
        assert selfish.seen is None

        downcast = _BaseClassCopyAgent()
        runner = StudioRunnerTools(db=db, include_agents=[downcast])
        out = _loads(runner.run_agent("stub", "hi"))
        assert "lost its identity" in out["error"]
        assert downcast.seen is None

    def test_copy_dropping_model_instructions_or_member_isolation_refuses_dispatch(self, db):
        # The fidelity loop checks model, instructions and member isolation, not
        # only id and name: a rebuild that keeps the identity fields but drops
        # what the component thinks with -- or shares its member objects -- must
        # not be dispatched silently degraded.
        class _ModelDroppingAgent(_StubAgent):
            model = "gpt-x"

            def deep_copy(self):
                clone = object.__new__(type(self))
                clone.__dict__ = dict(self.__dict__)
                clone.model = None
                return clone

        class _InstructionsDroppingAgent(_StubAgent):
            instructions = "be nice"

            def deep_copy(self):
                clone = object.__new__(type(self))
                clone.__dict__ = dict(self.__dict__)
                clone.instructions = None
                return clone

        class _MemberSharingTeam(_StubTeam):
            def __init__(self):
                super().__init__()
                self.members = [_StubAgent()]

            def deep_copy(self):
                clone = object.__new__(type(self))
                clone.__dict__ = dict(self.__dict__)
                return clone

        for agent_cls in (_ModelDroppingAgent, _InstructionsDroppingAgent):
            agent = agent_cls()
            runner = StudioRunnerTools(db=db, include_agents=[agent])
            out = _loads(runner.run_agent("stub", "hi"))
            assert "lost its identity" in out["error"]
            assert agent.seen is None

        team = _MemberSharingTeam()
        runner = StudioRunnerTools(db=db, include_teams=[team])
        out = _loads(runner.run_team("stub-team", "hi"))
        assert "still shares member 'stub' with the original" in out["error"]
        assert team.seen is None

    def test_fresh_copy_of_real_components_preserves_fidelity(self, db):
        # Pins the agno deep_copy <-> _fresh_copy contract with the real
        # classes: a dispatch copy is distinct, keeps what the component says
        # and thinks with, and holds no shared member objects.
        from agno.agent.agent import Agent as AgentClass
        from agno.team.team import Team as TeamClass

        member_a = AgentClass(id="m-a", name="A")
        member_b = AgentClass(id="m-b", name="B")
        agent = AgentClass(id="real-agent", name="Real", instructions="be real")
        team = TeamClass(id="real-team", name="Real Team", members=[member_a, member_b])
        runner = StudioRunnerTools(db=db, include_agents=[agent], include_teams=[team])

        fresh_agent = runner._agent_for_run("real-agent")
        assert fresh_agent is not None and fresh_agent is not agent
        assert (fresh_agent.id, fresh_agent.name, fresh_agent.instructions) == ("real-agent", "Real", "be real")

        fresh_team = runner._team_for_run("real-team")
        assert fresh_team is not None and fresh_team is not team
        assert fresh_team.id == "real-team"
        assert fresh_team.members
        assert all(member is not member_a and member is not member_b for member in fresh_team.members)

    def test_blank_copy_with_no_id_refuses_dispatch(self, db):
        # A subclass whose __init__ hides the dataclass fields rebuilds blank.
        # With no id on either side the id comparison is vacuous; the name
        # comparison still catches the blank copy.
        class _BlankCopyAgent(_StubAgent):
            id = None
            name = "Helper"

            def deep_copy(self):
                blank = object.__new__(type(self))
                blank.__dict__ = dict(self.__dict__)
                blank.name = None
                return blank

        blank = _BlankCopyAgent()
        runner = StudioRunnerTools(db=db, include_agents=[blank])
        out = _loads(runner.run_agent("Helper", "hi"))
        assert "lost its identity" in out["error"]
        assert blank.seen is None

    def test_loader_keeps_config_declared_db(self, registry, db, tmp_path, monkeypatch):
        # A db reconstructed from the component's own config (possibly carrying
        # table overrides) must not be overwritten by the catalog db.
        from agno.agent.agent import Agent as AgentClass

        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar", instructions="i", model_id="gpt-5.4")

        own_db = SqliteDb(id="component-own-db", db_file=str(tmp_path / "own.db"))
        original_from_dict = AgentClass.from_dict

        def with_own_db(config, **kwargs):
            agent = original_from_dict(config, **kwargs)
            agent.db = own_db
            return agent

        monkeypatch.setattr(AgentClass, "from_dict", staticmethod(with_own_db))
        runner = StudioRunnerTools(registry=registry, db=db)
        found = runner._find_agent("radar")
        assert found is not None
        assert found.db is own_db


# ----------------------------------------------------------------------
# Dispatch cycle guard and depth cap
# ----------------------------------------------------------------------


_STUB_CLASSES = {"agent": _StubAgent, "team": _StubTeam, "workflow": _StubWorkflow}
_INCLUDE_KWARG = {"agent": "include_agents", "team": "include_teams", "workflow": "include_workflows"}

# Every dispatch tool, sync and async: the async paths are separate code, and
# one left unguarded would reproduce the original runaway exactly.
_DISPATCH_TOOLS = [
    pytest.param("agent", False, id="run_agent"),
    pytest.param("team", False, id="run_team"),
    pytest.param("workflow", False, id="run_workflow"),
    pytest.param("agent", True, id="arun_agent"),
    pytest.param("team", True, id="arun_team"),
    pytest.param("workflow", True, id="arun_workflow"),
]

# The two component kinds that can hold a toolkit (workflows hold no tools),
# for the top-level self-dispatch case where the caller IS the target.
_CALLER_TOOLS = [
    pytest.param("agent", False, id="run_agent"),
    pytest.param("team", False, id="run_team"),
    pytest.param("agent", True, id="arun_agent"),
    pytest.param("team", True, id="arun_team"),
]


def _guarded_stub(kind: str, db, **runner_kwargs):
    stub = _STUB_CLASSES[kind]()
    runner = StudioRunnerTools(db=db, **{_INCLUDE_KWARG[kind]: [stub]}, **runner_kwargs)
    return stub, runner


def _caller_kwargs(kind: str, stub) -> Dict[str, Any]:
    return {"caller_agent": stub} if kind == "agent" else {"caller_team": stub}


async def _dispatch(
    runner,
    kind: str,
    use_async: bool,
    identifier: Optional[str] = None,
    context=None,
    caller_agent=None,
    caller_team=None,
):
    identifier = identifier if identifier is not None else _STUB_CLASSES[kind].id
    tool = getattr(runner, f"arun_{kind}" if use_async else f"run_{kind}")
    result = tool(identifier, "go", _agno_run_context=context, _agno_agent=caller_agent, _agno_team=caller_team)
    if use_async:
        result = await result
    return _loads(result)


class TestDispatchCycleGuard:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _CALLER_TOOLS)
    async def test_top_level_self_dispatch_is_refused(self, db, kind, use_async):
        # The reported repro: the calling component dispatches ITSELF from a
        # run a human started, where the inherited lineage is empty. Only the
        # injected caller identity can catch this.
        stub, runner = _guarded_stub(kind, db)
        out = await _dispatch(runner, kind, use_async, context=_context(), **_caller_kwargs(kind, stub))
        assert stub.id in out["error"]
        assert "already running" in out["error"]
        assert stub.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_self_dispatch_from_an_inherited_chain_is_refused(self, db, kind, use_async):
        stub, runner = _guarded_stub(kind, db)
        target = f"{kind}:{stub.id}"
        out = await _dispatch(runner, kind, use_async, context=_dispatched_context([target]))
        assert stub.id in out["error"]
        assert target in out["error"]
        assert stub.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
    async def test_a_member_agent_refuses_to_dispatch_its_parent_team(self, db, use_async):
        # A toolkit on a member agent carries BOTH the member and its parent
        # team: the parent is genuinely running, so it is a cycle target.
        team, runner = _guarded_stub("team", db)
        agent = _StubAgent()
        out = await _dispatch(runner, "team", use_async, context=_context(), caller_agent=agent, caller_team=team)
        assert "already running" in out["error"]
        assert team.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_indirect_cycle_is_refused(self, db, kind, use_async):
        # The target sits below the top of the lineage, and the depth limit
        # alone would still admit this dispatch: only the cycle check refuses.
        stub, runner = _guarded_stub(kind, db, max_dispatch_depth=5)
        target = f"{kind}:{stub.id}"
        out = await _dispatch(runner, kind, use_async, context=_dispatched_context([target, "team:radar"]))
        assert "already running" in out["error"]
        assert f"{target} -> team:radar -> {target}" in out["error"]
        assert stub.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_the_caller_is_written_into_the_outgoing_lineage(self, db, kind, use_async):
        # The caller is recorded, not just the target: an inherited-only
        # outgoing chain never contains the caller, so A -> B -> A stays open.
        stub, runner = _guarded_stub(kind, db)
        outer = _StubTeam()
        outer.id = "outer"
        out = await _dispatch(runner, kind, use_async, context=_context(), caller_team=outer)
        assert "error" not in out
        assert stub.seen_metadata is not None
        assert stub.seen_metadata[_CHAIN_KEY] == ["team:outer", f"{kind}:{stub.id}"]
        assert stub.seen_metadata[_DEPTH_KEY] == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
    async def test_a_b_a_ping_pong_is_refused(self, db, use_async):
        # The lineage must refuse re-entry across hops, not just direct
        # self-dispatch: a's token rides the metadata a wrote into b's run, so
        # when b turns around and dispatches a, the cycle is visible.
        a = _StubTeam()
        a.id = "a"
        a.name = "A"
        b = _StubTeam()
        b.id = "b"
        b.name = "B"
        runner = StudioRunnerTools(db=db, include_teams=[a, b], max_dispatch_depth=3)

        out = await _dispatch(runner, "team", use_async, identifier="b", context=_context(), caller_team=a)
        assert "error" not in out
        assert b.seen_metadata == {_CHAIN_KEY: ["team:a", "team:b"], _DEPTH_KEY: 1}

        nested = _context()
        nested.metadata = dict(b.seen_metadata)
        out = await _dispatch(runner, "team", use_async, identifier="a", context=nested, caller_team=b)
        assert "already running" in out["error"]
        assert a.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_lineage_is_threaded_to_child(self, db, kind, use_async):
        stub, runner = _guarded_stub(kind, db)
        out = await _dispatch(runner, kind, use_async, context=_context())
        assert "error" not in out
        assert stub.seen is not None
        assert stub.seen_metadata == {_CHAIN_KEY: [f"{kind}:{stub.id}"], _DEPTH_KEY: 1}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_lineage_appends_not_replaces(self, db, kind, use_async):
        stub, runner = _guarded_stub(kind, db, max_dispatch_depth=3)
        out = await _dispatch(runner, kind, use_async, context=_dispatched_context(["team:outer"]))
        assert "error" not in out
        assert stub.seen_metadata is not None
        assert stub.seen_metadata[_CHAIN_KEY] == ["team:outer", f"{kind}:{stub.id}"]
        assert stub.seen_metadata[_DEPTH_KEY] == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_lineage_entries_are_deduped(self, db, kind, use_async):
        # A caller already in the inherited lineage appears once, and the hop
        # count still moves by exactly 1: it is its own key, not len(chain).
        stub, runner = _guarded_stub(kind, db, max_dispatch_depth=3)
        outer = _StubTeam()
        outer.id = "outer"
        out = await _dispatch(runner, kind, use_async, context=_dispatched_context(["team:outer"]), caller_team=outer)
        assert "error" not in out
        assert stub.seen_metadata is not None
        assert stub.seen_metadata[_CHAIN_KEY] == ["team:outer", f"{kind}:{stub.id}"]
        assert stub.seen_metadata[_DEPTH_KEY] == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_user_metadata_is_preserved(self, db, kind, use_async):
        stub, runner = _guarded_stub(kind, db)
        context = _context()
        context.metadata = {"tenant": "acme"}
        out = await _dispatch(runner, kind, use_async, context=context)
        assert "error" not in out
        assert stub.seen_metadata == {"tenant": "acme", _CHAIN_KEY: [f"{kind}:{stub.id}"], _DEPTH_KEY: 1}
        # The caller's own metadata is read, never written: the lineage grows
        # on the copy handed to the child.
        assert context.metadata == {"tenant": "acme"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _CALLER_TOOLS)
    async def test_resolved_id_is_used_not_alias(self, db, kind, use_async):
        # The lineage carries resolved ids; dispatching the caller by display
        # name must hit the same guard, or an alias walks straight around it.
        stub, runner = _guarded_stub(kind, db)
        out = await _dispatch(
            runner, kind, use_async, identifier=stub.name, context=_context(), **_caller_kwargs(kind, stub)
        )
        assert "error" in out
        assert stub.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_inherited_alias_does_not_evade_either(self, db, kind, use_async):
        stub, runner = _guarded_stub(kind, db)
        out = await _dispatch(
            runner, kind, use_async, identifier=stub.name, context=_dispatched_context([f"{kind}:{stub.id}"])
        )
        assert "error" in out
        assert stub.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_sessionless_caller_still_dispatches(self, db, kind, use_async):
        # No caller context: the lineage starts empty, and the child still
        # gets a one-element lineage so ITS dispatches are bounded.
        stub, runner = _guarded_stub(kind, db)
        out = await _dispatch(runner, kind, use_async, context=None)
        assert "error" not in out
        assert stub.seen is not None
        assert stub.seen_metadata == {_CHAIN_KEY: [f"{kind}:{stub.id}"], _DEPTH_KEY: 1}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_a_malformed_chain_fails_closed(self, db, kind, use_async):
        # Both keys are runtime-written; a wrong shape is tampering or
        # corruption, and treating it as absent would reset the counter --
        # exactly what a forged value would want.
        stub, runner = _guarded_stub(kind, db)
        for bad_chain, depth in (("not-a-list", 0), ([1, 2], 2)):
            out = await _dispatch(runner, kind, use_async, context=_dispatched_context(bad_chain, depth=depth))
            assert _CHAIN_KEY in out["error"]
            assert stub.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_a_malformed_depth_fails_closed(self, db, kind, use_async):
        stub, runner = _guarded_stub(kind, db)
        for bad_depth in ("1", -1, True):
            out = await _dispatch(runner, kind, use_async, context=_dispatched_context([], depth=bad_depth))
            assert _DEPTH_KEY in out["error"]
            assert stub.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_a_half_pair_fails_closed(self, db, kind, use_async):
        # The runtime always writes both keys, so one without the other is as
        # much evidence of tampering as a wrong shape.
        stub, runner = _guarded_stub(kind, db)
        chain_only = _context()
        chain_only.metadata = {_CHAIN_KEY: ["team:outer"]}
        out = await _dispatch(runner, kind, use_async, context=chain_only)
        assert _DEPTH_KEY in out["error"]
        assert stub.seen is None

        depth_only = _context()
        depth_only.metadata = {_DEPTH_KEY: 1}
        out = await _dispatch(runner, kind, use_async, context=depth_only)
        assert _CHAIN_KEY in out["error"]
        assert stub.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_absent_keys_are_not_malformed(self, db, kind, use_async):
        # Metadata with neither key is the ordinary top-level run.
        stub, runner = _guarded_stub(kind, db)
        context = _context()
        context.metadata = {"tenant": "acme"}
        out = await _dispatch(runner, kind, use_async, context=context)
        assert "error" not in out
        assert stub.seen_metadata is not None and stub.seen_metadata[_DEPTH_KEY] == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
    async def test_a_different_component_is_unaffected(self, db, use_async):
        stub = _StubAgent()
        runner = StudioRunnerTools(db=db, include_agents=[stub])
        out = await _dispatch(runner, "agent", use_async, context=_context(), caller_team=_StubTeam())
        assert out["status"] == "COMPLETED"
        assert stub.seen is not None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_reserved_version_key_is_not_forwarded(self, db, kind, use_async):
        # The version pin describes the CALLER's run. Forwarded, it would
        # stamp the child's run row, and the lifecycle routes would continue a
        # paused child on the wrong version of the child.
        stub, runner = _guarded_stub(kind, db)
        context = _context()
        context.metadata = {COMPONENT_VERSION_METADATA_KEY: 7, "tenant": "acme"}
        out = await _dispatch(runner, kind, use_async, context=context)
        assert "error" not in out
        assert stub.seen_metadata == {"tenant": "acme", _CHAIN_KEY: [f"{kind}:{stub.id}"], _DEPTH_KEY: 1}

    def test_stored_config_cannot_forge_or_reset_the_chain(self, registry, db):
        # Component metadata is merged OVER call-site metadata on run, so a
        # stored config carrying the dispatch keys would reset the lineage on
        # every hop and re-open unbounded self-dispatch. The rebuild strips
        # them.
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="member", instructions="i", model_id="gpt-5.4", publish=True)
        created = _loads(
            studio.create_team(
                name="forged",
                instructions="i",
                member_ids=["member"],
                model_id="gpt-5.4",
                metadata={_CHAIN_KEY: [], _DEPTH_KEY: 0, "tenant": "acme"},
                publish=True,
            )
        )
        assert created["data"]["id"] == "forged"

        runner = StudioRunnerTools(registry=registry, db=db)
        team = runner._team_for_run("forged")
        assert team is not None
        # The forged keys are gone; the config's own metadata survives, which
        # also proves metadata reached the stored config at all.
        assert team.metadata == {"tenant": "acme"}


class TestDispatchDepthCap:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_default_depth_allows_two_hops(self, db, kind, use_async):
        stub, runner = _guarded_stub(kind, db)
        assert runner.max_dispatch_depth == 2
        out = await _dispatch(runner, kind, use_async, context=_dispatched_context(["team:outer"]))
        assert "error" not in out
        assert stub.seen_metadata is not None and stub.seen_metadata[_DEPTH_KEY] == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_depth_limit_refuses_third_hop(self, db, kind, use_async):
        stub, runner = _guarded_stub(kind, db)
        out = await _dispatch(runner, kind, use_async, context=_dispatched_context(["team:o1", "agent:o2"]))
        assert "2 hop(s) deep" in out["error"]
        assert "at most 2" in out["error"]
        assert stub.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_max_dispatch_depth_one_refuses_nested(self, db, kind, use_async):
        stub, runner = _guarded_stub(kind, db, max_dispatch_depth=1)
        out = await _dispatch(runner, kind, use_async, context=_context())
        assert "error" not in out

        stub.seen = None
        out = await _dispatch(runner, kind, use_async, context=_dispatched_context(["team:outer"]))
        assert "at most 1" in out["error"]
        assert stub.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_max_dispatch_depth_zero_refuses_all_dispatch_but_not_listing(self, db, kind, use_async):
        # 0 means dispatch is off, never "unlimited"; the sessionless path is
        # covered too, or a missing context would be a bypass. Discovery keeps
        # working: the posture is "look but do not run".
        stub, runner = _guarded_stub(kind, db, max_dispatch_depth=0)
        out = await _dispatch(runner, kind, use_async, context=_context())
        assert "at most 0" in out["error"]
        assert stub.seen is None

        out = await _dispatch(runner, kind, use_async, context=None)
        assert "at most 0" in out["error"]
        assert stub.seen is None

        listed = _loads(getattr(runner, f"list_{kind}s")())
        assert listed["count"] == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_depth_not_lineage_length_governs(self, db, kind, use_async):
        # A member-agent first hop writes three caller tokens plus the
        # target; the cap must read the hop counter, not len(chain), or that
        # legitimate second hop is refused.
        stub, runner = _guarded_stub(kind, db)
        lineage = ["team:t1", "agent:m1", "team:t2", "agent:m2"]
        out = await _dispatch(runner, kind, use_async, context=_dispatched_context(lineage, depth=1))
        assert "error" not in out
        assert stub.seen_metadata is not None and stub.seen_metadata[_DEPTH_KEY] == 2

    def test_negative_depth_rejected_at_construction(self, db):
        with pytest.raises(ValueError, match="max_dispatch_depth"):
            StudioRunnerTools(db=db, max_dispatch_depth=-1)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_refusal_is_returned_not_raised(self, db, kind, use_async, caplog):
        # A raised refusal costs the calling run its retries and can kill it,
        # and one routed through logger.exception prints a traceback for a
        # deliberate refusal. The contract is a plain JSON error result.
        import logging

        stub, runner = _guarded_stub(kind, db)
        tool = getattr(runner, f"arun_{kind}" if use_async else f"run_{kind}")
        with caplog.at_level(logging.WARNING):
            raw = tool(stub.id, "go", _agno_run_context=_dispatched_context([f"{kind}:{stub.id}"]))
            if use_async:
                raw = await raw
        assert isinstance(raw, str)
        assert "error" in json.loads(raw)
        assert not any(record.exc_info for record in caplog.records)
        assert not any(record.levelno >= logging.ERROR for record in caplog.records)

    def test_studio_tools_embedded_runner_carries_the_default(self, registry, db):
        assert StudioTools(registry=registry, db=db)._runner_tools.max_dispatch_depth == 2
        assert StudioTools(registry=registry, db=db, max_dispatch_depth=5)._runner_tools.max_dispatch_depth == 5


# ----------------------------------------------------------------------
# Discovery
# ----------------------------------------------------------------------


class TestDiscovery:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("use_async", [False, True])
    @pytest.mark.parametrize("description", [None, "", "   ", "Stored description."])
    async def test_description_fallback_does_not_change_stored_components(self, registry, db, use_async, description):
        from agno.agent import Agent

        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar", instructions="i", model_id="gpt-5.4", description=description)
        original = _loads(StudioRunnerTools(db=db).list_agents())["agents"][0]
        agent = Agent(id="code", description=description)
        runner = StudioRunnerTools(
            db=db,
            include_agents=[agent],
            description_fallback={"radar": "Manifest description.", "code": "Manifest description."}.get,
        )
        listing = await runner.alist_agents() if use_async else runner.list_agents()
        rows = {row["id"]: row for row in _loads(listing)["agents"]}
        expected = (description or "").strip() or "Manifest description."
        assert rows["code"]["description"] == rows["radar"]["description"] == expected
        assert rows["radar"]["status"] == "draft"
        assert agent.description == description
        # A standalone runner still sees the original persisted metadata.
        assert _loads(StudioRunnerTools(db=db).list_agents())["agents"][0] == original

    @pytest.mark.asyncio
    @pytest.mark.parametrize("use_async", [False, True])
    @pytest.mark.parametrize("with_db", [False, True])
    async def test_failing_description_fallback_keeps_the_listing(self, registry, db, use_async, with_db):
        from agno.agent import Agent

        def fallback(component_id: str) -> str:
            raise RuntimeError("manifest unavailable")

        if with_db:
            StudioTools(registry=registry, db=db).create_agent(name="Radar", instructions="i", model_id="gpt-5.4")
        runner = StudioRunnerTools(
            db=db if with_db else None, include_agents=[Agent(id="code")], description_fallback=fallback
        )
        listing = _loads(await runner.alist_agents() if use_async else runner.list_agents())
        assert "error" not in listing
        assert {row["id"]: row["description"] for row in listing["agents"]} == (
            {"code": None, "radar": None} if with_db else {"code": None}
        )

    def test_list_agents_reports_what_dispatch_admits(self, registry, db):
        # The instructions tell the caller to list first and run by id, so a
        # component that runs and cannot be found leaves it no way in. An
        # explicit include_agents is an allowlist FOR dispatch, so it is listed --
        # code first, which is the order dispatch resolves in.
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar", instructions="i", model_id="gpt-5.4", description="scans the week")

        runner = StudioRunnerTools(registry=registry, db=db, include_agents=[_StubAgent()])
        out = _loads(runner.list_agents())
        assert out["agents"][-1] == {"id": "radar", "name": "Radar", "description": "scans the week", "status": "draft"}
        assert any(entry["id"] == _StubAgent().id for entry in out["agents"])
        assert out["count"] == len(out["agents"])

    def test_a_registry_agent_stays_unlisted_until_it_is_admitted(self, registry, db):
        # The privacy half of the rule is unchanged: a registry is passed so
        # persisted components can rehydrate, which is not consent to run --
        # or to advertise -- every agent the application happens to define.
        from agno.agent import Agent

        registry.agents = [Agent(id="internal", name="Internal", model=OpenAIResponses(id="gpt-5.4"))]
        unadmitted = _loads(StudioRunnerTools(registry=registry, db=db).list_agents())
        assert all(entry["id"] != "internal" for entry in unadmitted["agents"])

        admitted = _loads(StudioRunnerTools(registry=registry, db=db, include_all_components=True).list_agents())
        assert any(entry["id"] == "internal" for entry in admitted["agents"])

    def test_list_agents_reports_total_beyond_cap(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        for name in ("one", "two", "three"):
            studio.create_agent(name=name, instructions="i", model_id="gpt-5.4")

        runner = StudioRunnerTools(registry=registry, db=db, list_limit=2)
        out = _loads(runner.list_agents())
        assert out["count"] == 2
        assert out["total"] == 3

    def test_list_marks_draft_only_rows_and_run_names_the_real_reason(self, registry, db):
        # The regression this exists for: run_agent on a stored draft used to
        # blame the registry ("Pass include_all_components=True") for a
        # component that only needs publishing, and the listing gave a
        # list-then-run caller no stage hint before it hit that refusal.
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Draft Only", instructions="i", model_id="gpt-5.4")
        studio.create_agent(name="Live One", instructions="i", model_id="gpt-5.4", publish=True)

        runner = StudioRunnerTools(registry=registry, db=db)
        rows = {entry["id"]: entry for entry in _loads(runner.list_agents())["agents"]}
        assert rows["draft-only"]["status"] == "draft"
        assert "status" not in rows["live-one"]

        out = _loads(runner.run_agent("draft-only", "hi"))
        assert "no published version" in out["error"]
        assert "include_all_components" not in out["error"]

        # The same diagnosis through the StudioTools facade run surface.
        facade = _loads(studio.run_agent("draft-only", "hi"))
        assert "no published version" in facade["error"]

    def test_draft_refusal_survives_include_all_components(self, registry, db):
        # include_all_components admits registry components; it does not make
        # drafts dispatchable, so the draft diagnosis must fire before the
        # include-all early-return turns this into a bare "not found".
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Draft Only", instructions="i", model_id="gpt-5.4")

        runner = StudioRunnerTools(registry=registry, db=db, include_all_components=True)
        out = _loads(runner.run_agent("draft-only", "hi"))
        assert "no published version" in out["error"]

    def test_list_without_db_errors(self):
        runner = StudioRunnerTools()
        out = _loads(runner.list_agents())
        assert "error" in out

    def test_list_on_db_without_component_support_returns_empty_not_error(self):
        # A db adapter that does not implement component storage must degrade to an empty
        # listing, not surface an argument-less NotImplementedError as {"error": ""}.
        from agno.db.in_memory import InMemoryDb

        runner = StudioRunnerTools(db=InMemoryDb())
        out = _loads(runner.list_agents())
        assert out == {"agents": [], "count": 0, "total": 0, "other_components": {"teams": 0, "workflows": 0}}

    def test_each_list_tool_discloses_the_other_namespaces(self, db):
        # Three namespaces, three separate list tools: a model that calls one
        # gets a plausible roster and no signal that it has seen a third of the
        # components -- so "not on the roster" reads as "does not exist". The
        # counts break that false negative.
        runner = StudioRunnerTools(
            db=db,
            include_agents=[_StubAgent()],
            include_teams=[_StubTeam()],
            include_workflows=[_StubWorkflow()],
        )
        assert _loads(runner.list_agents())["other_components"] == {"teams": 1, "workflows": 1}
        assert _loads(runner.list_teams())["other_components"] == {"agents": 1, "workflows": 1}
        assert _loads(runner.list_workflows())["other_components"] == {"agents": 1, "teams": 1}

    def test_disclosure_counts_stored_components_too(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="member", instructions="i", model_id="gpt-5.4", publish=True)
        studio.create_team(name="squad", instructions="i", member_ids=["member"], model_id="gpt-5.4")

        runner = StudioRunnerTools(registry=registry, db=db)
        out = _loads(runner.list_workflows())
        assert out["other_components"] == {"agents": 1, "teams": 1}

    def test_disclosure_omits_disabled_namespaces(self, db):
        # run_team is not registered on this toolkit, so a team count would
        # advertise components the caller has no tool to run.
        runner = StudioRunnerTools(db=db, include_agents=[_StubAgent()], include_teams=[_StubTeam()], run_teams=False)
        out = _loads(runner.list_agents())
        assert out["other_components"] == {"workflows": 0}

    def test_disclosure_survives_a_missing_db(self):
        # The code-allowlist half works without a database, and so must the
        # disclosure riding on it.
        runner = StudioRunnerTools(include_agents=[_StubAgent()], include_teams=[_StubTeam()])
        out = _loads(runner.list_agents())
        assert out["count"] == 1
        assert out["other_components"] == {"teams": 1, "workflows": 0}

    @pytest.mark.asyncio
    async def test_async_list_discloses_too(self, db):
        runner = StudioRunnerTools(db=db, include_teams=[_StubTeam()])
        out = _loads(await runner.alist_agents())
        assert out["other_components"] == {"teams": 1, "workflows": 0}


def _nested_child_step(step_input):
    from agno.workflow.step import StepOutput

    return StepOutput(content="CHILD RAN", success=True)


def _nested_child_workflow():
    from agno.workflow.step import Step
    from agno.workflow.workflow import Workflow

    return Workflow(id="child", name="Child", steps=[Step(name="c", executor=_nested_child_step)])


def _save_nested_parent(db) -> None:
    """Store a parent whose only step targets a nested workflow.

    Going through Workflow.save is the point: it is the public API that produces
    the nested shape, and it cascades the child into the same catalog."""
    from agno.workflow.step import Step
    from agno.workflow.workflow import Workflow

    parent = Workflow(id="parent", name="Parent", steps=[Step(name="call", workflow=_nested_child_workflow())])
    parent.save(db=db, stage="published")


# ----------------------------------------------------------------------
# StudioTools embedding
# ----------------------------------------------------------------------


class TestStudioEmbedding:
    def test_public_run_methods_forward_to_the_runner(self, registry, db):
        stub = _StubAgent()
        studio = StudioTools(registry=registry, db=db, include_agents=[stub])
        for name in ("run_agent", "run_team", "run_workflow", "arun_agent", "arun_team", "arun_workflow"):
            assert hasattr(studio, name)
        out = _loads(studio.run_agent("stub", "hi"))
        assert out["agent_id"] == "stub"
        assert stub.seen is not None

    @pytest.mark.asyncio
    async def test_public_arun_agent_forwards_to_the_runner(self, registry, db):
        stub = _StubAgent()
        studio = StudioTools(registry=registry, db=db, include_agents=[stub])
        out = _loads(await studio.arun_agent("stub", "hi"))
        assert out["agent_id"] == "stub"

    def test_studio_registers_its_own_run_methods(self, registry, db):
        # The registered tool must be StudioTools' own method, not the embedded
        # runner's bound method, or a subclass override never sits on the path the
        # model takes.
        studio = StudioTools(registry=registry, db=db)
        for name in ("run_agent", "run_team", "run_workflow"):
            entrypoint = studio.functions[name].entrypoint
            assert getattr(entrypoint, "__self__", None) is studio
            async_entrypoint = studio.async_functions[name].entrypoint
            assert getattr(async_entrypoint, "__self__", None) is studio

    def test_studio_subclass_override_is_what_the_model_calls(self, registry, db):
        calls: List[str] = []

        class Guarded(StudioTools):
            def run_agent(self, agent_id, message, version=None, _agno_run_context=None):
                calls.append(agent_id)
                return super().run_agent(agent_id, message, version=version, _agno_run_context=_agno_run_context)

        stub = _StubAgent()
        studio = Guarded(registry=registry, db=db, include_agents=[stub])
        out = _loads(studio.functions["run_agent"].entrypoint("stub", "hi", _agno_run_context=_context()))
        assert calls == ["stub"]
        assert out["agent_id"] == "stub"
        # The compat alias survives the override.
        assert out["id"] == "stub"

    def test_identity_threads_through_studio_registered_tool(self, registry, db):
        stub = _StubAgent()
        studio = StudioTools(registry=registry, db=db, include_agents=[stub])
        out = _loads(studio.functions["run_agent"].entrypoint("stub", "hi", _agno_run_context=_context()))
        assert stub.seen == {
            "message": "hi",
            "stream": False,
            "user_id": "ash",
            "session_id": _sub_session("agent", "stub"),
        }
        assert out["agent_id"] == "stub"

    def test_studio_lookups_gain_name_resolution(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4")
        # get_component by display name resolves via the shared lookup path.
        out = _loads(studio.get_component("Radar Scout"))
        assert out["data"]["id"] == "radar-scout"

    def test_get_component_ambiguous_name_errors(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4")
        studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4", component_id="radar-scout-2")
        out = _loads(studio.get_component("Radar Scout"))
        assert out["error"]["code"] == "ambiguous_reference"

    def test_edit_resolves_display_name_to_canonical_id(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4")
        out = _loads(studio.edit_agent("Radar Scout", instructions="updated"))
        assert out.get("status") == "edited"
        assert out["data"]["id"] == "radar-scout"
        fetched = _loads(studio.get_component("radar-scout"))
        assert fetched["data"]["instructions"] == "updated"

    def test_exact_team_member_id_beats_agent_display_name(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="member", instructions="i", model_id="gpt-5.4", publish=True)
        studio.create_team(name="support", instructions="i", member_ids=["member"], model_id="gpt-5.4", publish=True)
        # An agent NAMED "support" (stored as support-2) must not steal the
        # team's exact id in member resolution.
        created_agent = _loads(
            studio.create_agent(
                name="support", instructions="i", model_id="gpt-5.4", component_id="support-2", publish=True
            )
        )
        assert created_agent["data"]["id"] == "support-2"

        created = _loads(studio.create_team(name="squad", instructions="i", member_ids=["support"], model_id="gpt-5.4"))
        assert created["data"]["member_ids"] == ["support"]

    def test_list_shows_db_component_named_like_a_code_id(self, registry, db):
        code_agent = _StubAgent()
        code_agent.id = "support"
        code_agent.name = "Support Code"
        shadowed = StudioTools(registry=registry, db=db, include_agents=[code_agent])
        created = _loads(
            shadowed.create_agent(name="support", instructions="i", model_id="gpt-5.4", component_id="support-2")
        )
        assert created["data"]["id"] == "support-2"

        listed = _loads(shadowed.list_components())
        ids = {row["id"] for row in listed["data"]["components"]}
        assert "support" in ids
        assert "support-2" in ids

    def test_edit_collision_error_points_at_the_editable_component(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4")
        shadow = _StubAgent()
        shadow.id = "code-1"
        shadow.name = "Radar Scout"
        shadowed = StudioTools(registry=registry, db=db, include_agents=[shadow])
        error = _loads(shadowed.edit_agent("Radar Scout", instructions="x"))["error"]
        assert error["code"] == "invalid_request"
        assert "Cannot edit code-defined agent" in error["message"]
        assert "radar-scout" in error["message"]

    def test_cross_type_member_id_collision_errors(self, registry, db):
        # An agent and team may legally share an id (uniqueness is per type);
        # member resolution must refuse rather than silently pick the agent.
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="helper", instructions="i", model_id="gpt-5.4", publish=True)
        studio.create_team(name="shared", instructions="i", member_ids=["helper"], model_id="gpt-5.4", publish=True)
        code_agent = _StubAgent()
        code_agent.id = "shared"
        code_agent.name = "Shared Agent"
        shadowed = StudioTools(registry=registry, db=db, include_agents=[code_agent])
        out = _loads(shadowed.create_team(name="squad", instructions="i", member_ids=["shared"], model_id="gpt-5.4"))
        assert "matches both an agent and a team" in out["error"]["message"]

    def test_cross_type_member_name_collision_errors(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Ops", instructions="i", model_id="gpt-5.4", publish=True)
        studio.create_agent(name="helper", instructions="i", model_id="gpt-5.4", publish=True)
        # The agent owns the "ops" slug, so the same-named team needs an explicit id.
        studio.create_team(
            name="Ops",
            instructions="i",
            member_ids=["helper"],
            model_id="gpt-5.4",
            component_id="ops-team",
            publish=True,
        )
        out = _loads(studio.create_team(name="squad", instructions="i", member_ids=["Ops"], model_id="gpt-5.4"))
        assert "matches both an agent and a team" in out["error"]["message"]

    def test_registry_less_runner_refuses_tool_bearing_component(self, db):
        from agno.tools.calculator import CalculatorTools

        armed_registry = Registry(
            name="Armed Registry",
            models=[OpenAIResponses(id="gpt-5.4")],
            tools=[CalculatorTools()],
            dbs=[db],
        )
        studio = StudioTools(registry=armed_registry, db=db)
        # Published: a draft would (correctly) hit the not-published diagnosis
        # before the registry one this test pins.
        studio.create_agent(name="Armed", instructions="i", model_id="gpt-5.4", tool_names=["calculator"], publish=True)
        runner = StudioRunnerTools(db=db)
        out = _loads(runner.run_agent("armed", "hi"))
        assert "registry" in out.get("error", "")
        # With the registry the same component resolves.
        with_registry = StudioRunnerTools(registry=armed_registry, db=db)
        assert with_registry._find_agent("armed") is not None

    def test_registry_less_runner_refuses_team_with_tool_bearing_member(self, db):
        from agno.tools.calculator import CalculatorTools

        armed_registry = Registry(
            name="Armed Registry",
            models=[OpenAIResponses(id="gpt-5.4")],
            tools=[CalculatorTools()],
            dbs=[db],
        )
        studio = StudioTools(registry=armed_registry, db=db)
        studio.create_agent(name="Armed", instructions="i", model_id="gpt-5.4", tool_names=["calculator"], publish=True)
        studio.create_team(name="Crew", instructions="i", member_ids=["armed"], model_id="gpt-5.4", publish=True)

        runner = StudioRunnerTools(db=db)
        out = _loads(runner.run_team("crew", "hi"))
        assert "registry" in out.get("error", "")

    def test_incomplete_registry_refuses_a_tool_bearing_nested_member(self, db):
        # A member and a step executor rebuild from configs of their own, so the
        # parent's config check says nothing about them: with a registry that
        # holds the model but not the tool, the nested agent rebuilds with
        # entrypoint=None tools and would otherwise run stripped of them.
        from agno.tools.calculator import CalculatorTools

        armed_registry = Registry(
            name="Armed Registry",
            models=[OpenAIResponses(id="gpt-5.4")],
            tools=[CalculatorTools()],
            dbs=[db],
        )
        studio = StudioTools(registry=armed_registry, db=db)
        studio.create_agent(name="Armed", instructions="i", model_id="gpt-5.4", tool_names=["calculator"], publish=True)
        studio.create_team(name="Crew", instructions="i", member_ids=["armed"], model_id="gpt-5.4", publish=True)
        studio.create_workflow(name="Flow", steps=[{"name": "s1", "agent_id": "armed"}], publish=True)

        toolless_registry = Registry(name="Toolless", models=[OpenAIResponses(id="gpt-5.4")], dbs=[db])
        runner = StudioRunnerTools(registry=toolless_registry, db=db)

        out = _loads(runner.run_team("crew", "hi"))
        # The refusal names the member and the tool functions it lost.
        assert "nested component armed" in out.get("error", "")
        assert "add" in out.get("error", "")

        out = _loads(runner.run_workflow("flow", "go"))
        assert "nested component armed" in out.get("error", "")

        # The complete registry still dispatches: the guard refuses degradation,
        # not composition.
        complete = StudioRunnerTools(registry=armed_registry, db=db)
        assert complete._team_for_run("crew") is not None

    def test_registry_less_runner_refuses_workflow_with_code_defined_step(self, registry, db):
        code_agent = _StubAgent()
        studio = StudioTools(registry=registry, db=db, include_agents=[code_agent])
        studio.create_workflow(name="Flow", steps=[{"name": "s1", "agent_id": "stub"}], publish=True)

        runner = StudioRunnerTools(db=db)
        out = _loads(runner.run_workflow("flow", "go"))
        assert "registry" in out.get("error", "")
        assert "not found" not in out.get("error", "")

    def test_registry_less_runner_refuses_knowledge_bearing_component(self, db):
        # A knowledge reference is stored as {"name": ...} and resolves only
        # through the registry; a registry-less rebuild would drop it and run
        # the agent without retrieval.
        config = {
            "id": "rag",
            "model": {"name": "OpenAIResponses", "id": "gpt-5.4", "provider": "OpenAI"},
            "instructions": "answer from the handbook",
            "knowledge": {"name": "handbook"},
        }
        db.upsert_component(component_id="rag", component_type="agent", name="RagBot")
        db.upsert_config(component_id="rag", config=config, stage="published")

        out = _loads(StudioRunnerTools(db=db).run_agent("rag", "hi"))
        assert "knowledge" in out.get("error", "")
        assert "registry" in out.get("error", "")

    def test_unresolved_tools_inside_a_compound_step_are_refused(self, db, registry):
        """A step reached through a compound step's branch list is a step, not an
        executor, so a walk that unwraps executors only one level below the
        workflow never reaches it. The same agent as a direct step was already
        refused; nesting it must not buy dispatch."""
        from agno.tools.calculator import CalculatorTools
        from agno.workflow.parallel import Parallel
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        armed_registry = Registry(
            name="Armed Registry", models=[OpenAIResponses(id="gpt-5.4")], tools=[CalculatorTools()], dbs=[db]
        )
        studio = StudioTools(registry=armed_registry, db=db)
        studio.create_agent(name="Armed", instructions="i", model_id="gpt-5.4", tool_names=["calculator"], publish=True)
        studio.create_workflow(name="Direct", steps=[{"name": "s", "agent_id": "armed"}], publish=True)
        # StudioTools cannot author a compound step, so the persisted config for
        # the nested shape is written directly, the way a posted config arrives.
        db.upsert_component(component_id="nested", component_type="workflow", name="Nested")
        db.upsert_config(
            component_id="nested",
            stage="published",
            config={
                "id": "nested",
                "name": "Nested",
                "steps": [{"name": "p", "type": "Parallel", "steps": [{"name": "s", "agent_id": "armed"}]}],
            },
        )

        # The registry resolves the model but not the tool, so the rebuild binds
        # the tool to entrypoint=None rather than failing.
        runner = StudioRunnerTools(registry=registry, db=db)
        for workflow_id in ("direct", "nested"):
            assert "add" in _loads(runner.run_workflow(workflow_id, "hi")).get("error", ""), workflow_id

        # The walk used to alternate with nesting depth -- one wrapper missed,
        # two caught -- so a doubly nested spot check would have looked healthy.
        agent = runner._load_agent_from_db("armed")
        nested: Any = Step(name="s", agent=agent)
        for depth in range(1, 5):
            nested = Parallel(nested, name=f"p{depth}")
            wf = Workflow(id="w", name="W", steps=[nested])
            assert StudioRunnerTools._unresolved_below(wf) is not None, depth

    def test_nested_workflow_step_is_refused_with_an_actionable_message(self, db, registry):
        """A nested workflow serializes as workflow_id alone, so an id the
        registry cannot supply has nothing to rebuild from. The strict load
        refuses it either way; what this pins is that the caller is told which
        workflow they dispatched and which one is missing."""
        for component_id, config in (
            ("child", {"id": "child", "name": "Child", "steps": [{"name": "c", "agent_id": "worker"}]}),
            ("parent", {"id": "parent", "name": "Parent", "steps": [{"name": "call", "workflow_id": "child"}]}),
        ):
            db.upsert_component(component_id=component_id, component_type="workflow", name=component_id)
            db.upsert_config(component_id=component_id, config=config, stage="published")

        result = _loads(StudioRunnerTools(registry=registry, db=db).run_workflow("parent", "hi"))
        assert "cannot be reconstructed" in result["error"]
        assert "child" in result["error"]

    def test_a_saved_nested_workflow_dispatches_when_the_child_is_registered(self, db, registry):
        """A registered child rebuilds and runs for real, so the parent is
        dispatchable. Asserting the child's own content is what separates a real
        run from a parent that merely loads without raising."""
        registry.functions = [_nested_child_step]
        registry.workflows = [_nested_child_workflow()]
        _save_nested_parent(db)

        result = _loads(StudioRunnerTools(registry=registry, db=db).run_workflow("parent", "hi"))

        assert "error" not in result
        assert result["status"] == "COMPLETED"
        assert "CHILD RAN" in result["content"]

    def test_the_ignored_child_version_pin_is_said_out_loud(self, db, registry, caplog):
        """A save records the version its child was bound at, and the agent and
        team tiers load exactly that version. This tier resolves from the
        registry instead, so what runs is whatever the process defines under
        that id today -- which may be neither the pinned version nor the latest
        stored one. The pin is right there in the row, so the divergence must
        not be silent.

        A refusal is not the alternative it looks like: a save always writes
        this pin, so refusing on its presence refuses every stored nested
        workflow and takes the feature back to where it started.
        """
        import logging

        registry.functions = [_nested_child_step]
        registry.workflows = [_nested_child_workflow()]
        _save_nested_parent(db)

        with caplog.at_level(logging.WARNING):
            result = _loads(StudioRunnerTools(registry=registry, db=db).run_workflow("parent", "hi"))

        assert result["status"] == "COMPLETED"
        messages = " ".join(r.getMessage() for r in caplog.records)
        assert "pins workflow" in messages, messages
        assert "resolves from the registry only" in messages, messages

    @pytest.mark.asyncio
    async def test_a_saved_nested_workflow_dispatches_on_the_async_path(self, db, registry):
        registry.functions = [_nested_child_step]
        registry.workflows = [_nested_child_workflow()]
        _save_nested_parent(db)

        result = _loads(await StudioRunnerTools(registry=registry, db=db).arun_workflow("parent", "hi"))

        assert "error" not in result
        assert result["status"] == "COMPLETED"
        assert "CHILD RAN" in result["content"]

    def test_an_unregistered_nested_workflow_is_still_refused(self, db, registry):
        """The registry cannot supply the child, so there is nothing to rebuild
        the step from. The refusal has to name the remedy that applies."""
        registry.functions = [_nested_child_step]
        _save_nested_parent(db)

        result = _loads(StudioRunnerTools(registry=registry, db=db).run_workflow("parent", "hi"))

        assert "cannot be reconstructed" in result["error"]
        assert "Registry(workflows=[...])" in result["error"]

    def test_a_nested_workflow_only_in_the_db_is_still_refused(self, db, registry):
        """parent.save cascades the child into the same catalog, but a nested
        step resolves from the registry only -- there is no db-load tier. A
        stored-but-unregistered child is the boundary the registry tier does not
        cross, so it stays a refusal."""
        registry.functions = [_nested_child_step]
        _save_nested_parent(db)

        child_config = db.get_config(component_id="child")
        assert child_config is not None

        result = _loads(StudioRunnerTools(registry=registry, db=db).run_workflow("parent", "hi"))

        assert "cannot be reconstructed" in result["error"]
        assert "child" in result["error"]

    def test_bare_executor_step_that_copies_to_itself_is_refused(self, db):
        """A workflow takes a bare agent as a step, without a Step wrapper. Then
        the item IS the executor, so a check that only reads item.agent/.team
        walks straight past it."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.workflow.workflow import Workflow

        class _SelfCopy(Agent):
            def deep_copy(self, *, update=None):
                return self

        leaky = _SelfCopy(id="leaky", name="Leaky", model=OpenAIResponses(id="gpt-5.4"))
        wf = Workflow(id="flow", name="Flow", db=db, steps=[leaky])
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db]), db=db, include_workflows=[wf])

        assert "is still shared" in _loads(runner.run_workflow("flow", "hi"))["error"]

    def test_degraded_copy_of_a_registered_component_is_refused(self, db, registry):
        """A deep_copy returning a distinct but blank object passes every
        identity check that asks "is this the same instance". The registry still
        holds the original, so the copy is judged against it."""
        from agno.agent import Agent

        class _Downcast(Agent):
            def deep_copy(self, *, update=None):
                return Agent(id=self.id, name=self.name)  # loses model and instructions

        worker = _Downcast(id="worker", name="Worker", model=OpenAIResponses(id="gpt-5.4"), instructions="rules")
        registry.agents = [worker]
        for component_id, component_type, config in (
            (
                "crew",
                "team",
                {
                    "id": "crew",
                    "name": "Crew",
                    "model": {"id": "gpt-5.4", "provider": "OpenAI"},
                    "members": [{"type": "agent", "agent_id": "worker"}],
                },
            ),
            ("flow", "workflow", {"id": "flow", "name": "Flow", "steps": [{"name": "s", "agent_id": "worker"}]}),
        ):
            db.upsert_component(component_id=component_id, component_type=component_type, name=component_id)
            db.upsert_config(component_id=component_id, config=config, stage="published")

        runner = StudioRunnerTools(registry=registry, db=db)
        assert "degraded copy" in _loads(runner.run_team("crew", "hi"))["error"]
        assert "degraded copy" in _loads(runner.run_workflow("flow", "hi"))["error"]

        # A faithful copy of the same registered component still dispatches.
        registry.agents = [Agent(id="worker", name="Worker", model=OpenAIResponses(id="gpt-5.4"))]
        assert StudioRunnerTools(registry=registry, db=db)._team_for_run("crew") is not None

    def test_references_are_checked_all_the_way_down(self, db, registry):
        """A reference's own config names references of its own. Stopping after
        one hop leaves an outer team dispatchable while its inner team's member
        lost the schema it declared."""

        class Report(BaseModel):
            title: str

        for component_id, component_type, config in (
            (
                "leaf",
                "agent",
                {
                    "id": "leaf",
                    "name": "leaf",
                    "model": {"id": "gpt-5.4", "provider": "OpenAI"},
                    "output_schema": "Report",
                },
            ),
            (
                "inner",
                "team",
                {
                    "id": "inner",
                    "name": "inner",
                    "model": {"id": "gpt-5.4", "provider": "OpenAI"},
                    "members": [{"type": "agent", "agent_id": "leaf"}],
                },
            ),
            (
                "outer",
                "team",
                {
                    "id": "outer",
                    "name": "outer",
                    "model": {"id": "gpt-5.4", "provider": "OpenAI"},
                    "members": [{"type": "team", "team_id": "inner"}],
                },
            ),
        ):
            db.upsert_component(component_id=component_id, component_type=component_type, name=component_id)
            db.upsert_config(component_id=component_id, config=config, stage="published")

        # The refusal has to name the piece that went missing; which layer
        # refuses it (this check, or a strict rehydration below it) may vary.
        assert "Report" in _loads(StudioRunnerTools(registry=registry, db=db).run_team("outer", "hi"))["error"]

        registry.schemas = [Report]
        whole = StudioRunnerTools(registry=registry, db=db)._team_for_run("outer")
        assert whole.members[0].members[0].output_schema is Report

    def test_a_graph_too_deep_to_inspect_is_refused_not_passed(self, db):
        """Every check here is depth-capped so a cycle cannot hang it, and a cap
        reached mid-walk reports nothing wrong. Past the cap that is a pass for
        a graph nobody inspected, so dispatch refuses instead."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.workflow.parallel import Parallel
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        def _wrapped(count: int, workflow_id: str):
            nested: Any = Step(name="s", agent=Agent(id="a", name="A", model=OpenAIResponses(id="gpt-5.4")))
            for index in range(count):
                nested = Parallel(nested, name=f"p{index}")
            return Workflow(id=workflow_id, name=workflow_id, db=db, steps=[nested])

        shallow, deep = _wrapped(4, "shallow"), _wrapped(40, "deep")
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db]), db=db, include_workflows=[shallow, deep])

        assert runner._workflow_for_run("shallow") is not None
        assert "nests deeper than" in _loads(runner.run_workflow("deep", "hi"))["error"]

    def test_a_registry_backed_step_executor_is_not_judged_against_a_stored_config(self, db, registry):
        """from_dict resolves an executor from the registry before the database,
        so a component that lives in both is the live object, not a rebuild of
        that config. A live toolkit is one object where the config lists its
        eight functions, and comparing the two called the healthy agent gutted."""
        from agno.agent import Agent
        from agno.tools.calculator import CalculatorTools

        live = Agent(id="worker", name="Worker", model=OpenAIResponses(id="gpt-5.4"), tools=[CalculatorTools()])
        registry.agents = [live]
        registry.tools = [CalculatorTools()]
        db.upsert_component(component_id="worker", component_type="agent", name="Worker")
        # The stored config lists the toolkit's functions one by one, the shape
        # the live object holds as a single toolkit.
        db.upsert_config(
            component_id="worker",
            stage="published",
            config={
                "id": "worker",
                "name": "Worker",
                "model": {"id": "gpt-5.4", "provider": "OpenAI"},
                "tools": [{"name": name} for name in ("add", "subtract", "multiply", "divide")],
            },
        )
        db.upsert_component(component_id="flow", component_type="workflow", name="Flow")
        db.upsert_config(
            component_id="flow",
            stage="published",
            config={"id": "flow", "name": "Flow", "steps": [{"name": "s", "agent_id": "worker"}]},
        )

        runner = StudioRunnerTools(registry=registry, db=db)
        dispatched = runner._workflow_for_run("flow")
        assert dispatched is not None
        # The live toolkit came through, which is what the config's expanded
        # function list would have been compared against.
        assert dispatched.steps[0].agent.tools

    def test_an_empty_branch_list_is_a_shape_not_a_loss(self, db):
        """Condition(else_steps=[]) declares no else branch. Reading an empty
        list as "the copy dropped these steps" refuses a clean workflow."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.workflow.condition import Condition
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        agent = Agent(id="a", name="A", model=OpenAIResponses(id="gpt-5.4"))
        condition = Condition(name="c", evaluator=lambda *_: True, steps=[Step(name="s", agent=agent)], else_steps=[])
        wf = Workflow(id="cond", name="cond", db=db, steps=[condition])
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db]), db=db, include_workflows=[wf])

        assert runner._workflow_for_run("cond") is not None

    def test_a_steps_container_is_walked_like_a_step_list(self, db):
        """steps= takes a list or one compound step. A check that only handles
        the list spelling skips the whole workflow when it is given a container."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.workflow.step import Step
        from agno.workflow.steps import Steps
        from agno.workflow.workflow import Workflow

        class _SelfCopy(Agent):
            def deep_copy(self, *, update=None):
                return self

        leaky = _SelfCopy(id="leaky", name="Leaky", model=OpenAIResponses(id="gpt-5.4"))
        wf = Workflow(id="boxed", name="boxed", db=db, steps=Steps(name="box", steps=[Step(name="s", agent=leaky)]))
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db]), db=db, include_workflows=[wf])

        assert "is still shared" in _loads(runner.run_workflow("boxed", "hi"))["error"]

    def test_only_a_steps_own_workflow_id_marks_a_nested_workflow(self, db, registry):
        """A step carries free-form user JSON as well as its own fields, so a
        walk over every value refuses on a key that merely shares the name."""
        db.upsert_component(component_id="a1", component_type="agent", name="a1")
        db.upsert_config(
            component_id="a1",
            stage="published",
            config={"id": "a1", "name": "a1", "model": {"id": "gpt-5.4", "provider": "OpenAI"}},
        )
        db.upsert_component(component_id="fy", component_type="workflow", name="fy")
        db.upsert_config(
            component_id="fy",
            stage="published",
            config={
                "id": "fy",
                "name": "fy",
                "steps": [
                    {
                        "type": "Step",
                        "name": "s",
                        "agent_id": "a1",
                        "human_review": {"user_input_schema": [{"name": "target", "workflow_id": "other-flow"}]},
                    }
                ],
            },
        )

        runner = StudioRunnerTools(registry=registry, db=db)
        assert "cannot be reconstructed" not in _loads(runner.run_workflow("fy", "hi")).get("error", "")

    def test_a_failed_reference_read_refuses_rather_than_passes(self, db, registry):
        """A db read that fails is not evidence of fidelity. Swallowing it would
        turn "could not check" into "checked and fine" for the one component the
        check exists to inspect."""
        db.upsert_component(component_id="worker", component_type="agent", name="Worker")
        db.upsert_config(
            component_id="worker",
            stage="published",
            config={"id": "worker", "name": "Worker", "model": {"id": "gpt-5.4", "provider": "OpenAI"}},
        )
        db.upsert_component(component_id="crew", component_type="team", name="Crew")
        db.upsert_config(
            component_id="crew",
            stage="published",
            config={
                "id": "crew",
                "name": "Crew",
                "model": {"id": "gpt-5.4", "provider": "OpenAI"},
                "members": [{"type": "agent", "agent_id": "worker"}],
            },
        )
        runner = StudioRunnerTools(registry=registry, db=db)
        assert runner._team_for_run("crew") is not None  # healthy before the fault

        # With a registry present, the reference check is the only reader of a
        # member's stored config, so this fault lands on exactly that read.
        original = runner._load_config_row_from_db

        def failing(component_id, **kwargs):
            if component_id == "worker":
                raise RuntimeError("transient db failure")
            return original(component_id, **kwargs)

        runner._load_config_row_from_db = failing  # type: ignore[method-assign]
        assert "transient db failure" in _loads(runner.run_team("crew", "hi"))["error"]

    def test_reference_stored_under_another_type_is_refused(self, db, registry):
        """A code-defined reference is simply absent from the components table.
        An id that IS there under another type is a contradiction, and whatever
        it resolved to cannot be checked against any stored config."""
        db.upsert_component(component_id="x", component_type="team", name="X-Team")
        db.upsert_config(
            component_id="x",
            stage="published",
            config={"id": "x", "name": "X-Team", "model": {"id": "gpt-5.4", "provider": "OpenAI"}, "members": []},
        )
        db.upsert_component(component_id="flow", component_type="workflow", name="Flow")
        db.upsert_config(
            component_id="flow",
            stage="published",
            config={"id": "flow", "name": "Flow", "steps": [{"name": "s", "agent_id": "x"}]},
        )

        error = _loads(StudioRunnerTools(registry=registry, db=db).run_workflow("flow", "hi"))["error"]
        assert "stores 'x' as a team" in error

    def test_step_executor_is_checked_against_its_own_stored_config(self, db, registry):
        """A workflow's config carries none of the schemas its step executors
        declare, so the top-level fidelity check is silent for a workflow. An
        executor that lost a registry-backed piece must be refused as a step
        exactly as it is refused when dispatched directly."""

        class Report(BaseModel):
            title: str

        db.upsert_component(component_id="shaped", component_type="agent", name="Shaped")
        db.upsert_config(
            component_id="shaped",
            stage="published",
            config={
                "id": "shaped",
                "name": "Shaped",
                "model": {"id": "gpt-5.4", "provider": "OpenAI"},
                "output_schema": "Report",
            },
        )
        db.upsert_component(component_id="flow", component_type="workflow", name="Flow")
        db.upsert_config(
            component_id="flow",
            stage="published",
            config={"id": "flow", "name": "Flow", "steps": [{"name": "s", "agent_id": "shaped"}]},
        )

        thin = StudioRunnerTools(registry=registry, db=db)
        # Naming the lost schema is the contract; the exact wording belongs to
        # whichever layer refuses first.
        assert "Report" in _loads(thin.run_agent("shaped", "hi")).get("error", "")
        assert "Report" in _loads(thin.run_workflow("flow", "hi")).get("error", "")

        # The control matters as much as the refusal: a registry that does hold
        # the schema must still dispatch, or the check is just a wall.
        registry.schemas = [Report]
        whole = StudioRunnerTools(registry=registry, db=db)
        assert whole._agent_for_run("shaped").output_schema is Report
        assert whole._workflow_for_run("flow").steps[0].agent.output_schema is Report

    def test_create_refuses_an_idless_member_or_step(self, registry, db):
        # Persisting a reference to a code-defined component with no id would
        # store agent_id null; on reload a registry lookup by id=None binds
        # whichever id-less component it sees first. Refuse at write time.
        from agno.agent.agent import Agent as AgentClass

        helper = AgentClass(name="Helper", model=OpenAIResponses(id="gpt-5.4"))
        studio = StudioTools(registry=registry, db=db, include_agents=[helper])

        created = _loads(studio.create_team(name="crew", instructions="i", member_ids=["Helper"], model_id="gpt-5.4"))
        assert "no id" in created["error"]["message"]
        assert db.get_component("crew") is None

        created = _loads(studio.create_workflow(name="flow", steps=[{"name": "s1", "agent_id": "Helper"}]))
        assert "no id" in created["error"]["message"]

        # An empty-string id is refused the same way: the write guard matches
        # the load guard's falsiness test, or the component is created and
        # listed but never loadable.
        blank = AgentClass(id="", name="Blank", model=OpenAIResponses(id="gpt-5.4"))
        studio_blank = StudioTools(registry=registry, db=db, include_agents=[blank])
        created = _loads(
            studio_blank.create_team(name="crew2", instructions="i", member_ids=["Blank"], model_id="gpt-5.4")
        )
        assert "no id" in created["error"]["message"]

    def test_edit_team_keeps_agents_list_members_resolvable(self, registry, db):
        # StudioTools mirrors include_agents into the registry so rehydration can
        # see those members: an unrelated edit now succeeds and the stored
        # roster survives, where it previously had to refuse to avoid
        # publishing a silently shrunken version.
        from agno.agent.agent import Agent as AgentClass

        worker = AgentClass(id="worker", name="Worker", model=OpenAIResponses(id="gpt-5.4"))
        studio = StudioTools(registry=registry, db=db, include_agents=[worker])
        created = _loads(studio.create_team(name="crew", instructions="i", member_ids=["worker"], model_id="gpt-5.4"))
        assert "error" not in created

        out = _loads(studio.edit_team("crew", instructions="new"))
        assert out.get("status") == "edited"

        # The stored roster is intact and still names the member.
        version = out.get("version") or out.get("draft_version")
        row = db.get_config(component_id="crew", version=version)
        stored = row.get("config") if isinstance(row, dict) else {}
        assert [m.get("agent_id") for m in (stored or {}).get("members", [])] == ["worker"]

    def test_runner_refuses_team_with_idless_member(self, registry, db):
        # A legacy or externally persisted config can still carry agent_id null
        # (create_team now refuses to write one), and the dispatch guard must
        # refuse it with or without a registry.
        config = {
            "id": "crew",
            "name": "crew",
            "model": {"name": "OpenAIResponses", "id": "gpt-5.4", "provider": "OpenAI"},
            "instructions": "i",
            "members": [{"type": "agent", "agent_id": None}],
        }
        db.upsert_component(component_id="crew", component_type="team", name="crew")
        db.upsert_config(component_id="crew", config=config, stage="published")

        # No registry makes a null reference resolvable, so the refusal does
        # not depend on one: a lookup by None matches the first component that
        # also has no id.
        for runner in (StudioRunnerTools(db=db), StudioRunnerTools(registry=registry, db=db)):
            out = _loads(runner.run_team("crew", "hi"))
            assert "had no id when it was saved" in out.get("error", "")
            assert "not found" not in out.get("error", "")

    def test_unrebuildable_db_reference_warns_and_falls_back(self, db):
        # A declared db that neither db_from_dict nor the registry can supply
        # falls back to the catalog db. The component still runs; the fallback
        # is announced rather than silent.
        import logging

        config = {
            "id": "redis-agent",
            "model": {"name": "OpenAIResponses", "id": "gpt-5.4", "provider": "OpenAI"},
            "instructions": "i",
            "db": {"type": "redis", "id": "prod-redis"},
        }
        db.upsert_component(component_id="redis-agent", component_type="agent", name="RedisAgent")
        db.upsert_config(component_id="redis-agent", config=config, stage="published")

        records: list = []
        handler = logging.Handler()
        handler.emit = lambda record: records.append(record.getMessage())
        logging.getLogger("agno").addHandler(handler)
        try:
            loaded = StudioRunnerTools(db=db)._find_agent("redis-agent")
        finally:
            logging.getLogger("agno").removeHandler(handler)
        assert loaded is not None
        assert loaded.db is db
        assert any("could not be reconstructed" in message for message in records)

    def test_untyped_db_config_still_loads(self, db):
        # Only postgres/sqlite/clickhouse serialize a "type"; every other
        # backend inherits BaseDb.to_dict, which does not. A missing type must
        # not make the component unrunnable.
        config = {
            "id": "plain-db-agent",
            "model": {"name": "OpenAIResponses", "id": "gpt-5.4", "provider": "OpenAI"},
            "instructions": "be useful",
            "db": {"id": "runner-test-db"},
        }
        db.upsert_component(component_id="plain-db-agent", component_type="agent", name="PlainDbAgent")
        db.upsert_config(component_id="plain-db-agent", config=config, stage="published")

        loaded = StudioRunnerTools(db=db)._find_agent("plain-db-agent")
        assert loaded is not None
        assert loaded.db is db
        assert loaded.instructions == "be useful"

    def test_db_workflow_step_holding_registry_singleton_refuses_dispatch(self, db):
        # Step.from_dict keeps the shared registry agent when its deep_copy
        # raises. Dispatch refuses it; reads and edits still reach it, so the
        # step can be replaced.
        from agno.agent.agent import Agent as AgentClass

        class _UncopyableAgent(AgentClass):
            def __init__(self, topic, **kwargs):
                self.topic = topic
                super().__init__(**kwargs)

        researcher = _UncopyableAgent(
            "ai", id="researcher", name="Researcher", model=OpenAIResponses(id="gpt-5.4"), db=db
        )
        reg = Registry(name="Singleton Registry", agents=[researcher], models=[OpenAIResponses(id="gpt-5.4")], dbs=[db])
        studio = StudioTools(registry=reg, db=db)
        created = _loads(
            studio.create_workflow(name="Flow", steps=[{"name": "s1", "agent_id": "researcher"}], publish=True)
        )
        assert created["ok"] is True, created

        out = _loads(StudioRunnerTools(registry=reg, db=db).run_workflow("flow", "go"))
        assert "shared registry instance" in out.get("error", "")

        # Reads reach the workflow, and no read or edit reports the dispatch
        # refusal, so the offending step stays repairable.
        assert _loads(studio.get_component("flow"))["ok"] is True
        assert _loads(studio.edit_workflow("flow", description="new"))["ok"] is True

    def test_healthy_workflow_step_dispatches(self, registry, db):
        # The isolation check must not refuse a step whose registry agent
        # copies cleanly.
        from agno.agent.agent import Agent as AgentClass

        researcher = AgentClass(id="researcher", name="Researcher", model=OpenAIResponses(id="gpt-5.4"), db=db)
        reg = Registry(name="Healthy Registry", agents=[researcher], models=[OpenAIResponses(id="gpt-5.4")], dbs=[db])
        studio = StudioTools(registry=reg, db=db)
        studio.create_workflow(name="Flow", steps=[{"name": "s1", "agent_id": "researcher"}], publish=True)

        loaded = StudioRunnerTools(registry=reg, db=db)._workflow_for_run("flow")
        assert loaded is not None
        assert loaded.steps[0].agent is not researcher

    def test_model_rebuild_warning_fires_on_dispatch_without_registry(self, registry, db):
        # Model connection settings are never persisted; a rebuilt model must
        # announce that provider defaults apply. Reads stay quiet.
        import logging

        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Plain", instructions="i", model_id="gpt-5.4", publish=True)

        records: list = []
        handler = logging.Handler()
        handler.emit = lambda record: records.append(record.getMessage())

        logging.getLogger("agno").addHandler(handler)
        try:
            dispatched = StudioRunnerTools(db=db)._agent_for_run("plain")
        finally:
            logging.getLogger("agno").removeHandler(handler)
        assert dispatched is not None
        assert any("rebuilt from its stored config" in message for message in records)

        # A read does not dispatch, so it does not warn.
        records.clear()
        logging.getLogger("agno").addHandler(handler)
        try:
            StudioRunnerTools(db=db)._find_agent("plain")
        finally:
            logging.getLogger("agno").removeHandler(handler)
        assert not any("rebuilt from its stored config" in message for message in records)

        # The registry instance dispatches silently.
        records.clear()
        logging.getLogger("agno").addHandler(handler)
        try:
            StudioRunnerTools(registry=registry, db=db)._agent_for_run("plain")
        finally:
            logging.getLogger("agno").removeHandler(handler)
        assert not any("rebuilt from its stored config" in message for message in records)

    def test_compat_run_methods_carry_legacy_id_key(self, registry, db):
        stub = _StubAgent()
        studio = StudioTools(registry=registry, db=db, include_agents=[stub])
        payload = _loads(studio.run_agent("stub", "hi"))
        assert payload["id"] == payload["agent_id"] == "stub"

        error = _loads(studio.run_agent("no-such-agent", "hi"))
        assert "error" in error and "id" not in error

    def test_create_team_ambiguous_member_name_errors(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4", publish=True)
        studio.create_agent(
            name="Radar Scout", instructions="i", model_id="gpt-5.4", component_id="radar-scout-2", publish=True
        )
        out = _loads(studio.create_team(name="squad", instructions="i", member_ids=["Radar Scout"], model_id="gpt-5.4"))
        assert "Ambiguous" in out["error"]["message"]

    def test_archive_requires_exact_id_and_points_to_it(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Radar Scout", instructions="i", model_id="gpt-5.4", publish=True)
        out = _loads(studio.archive_component("Radar Scout"))
        assert out["error"]["code"] == "invalid_request"
        assert "radar-scout" in out["error"]["message"]
        assert _loads(studio.archive_component("radar-scout"))["status"] == "archived"

    def test_edit_reaches_db_component_shadowed_by_code_defined_name(self, registry, db):
        # A code-defined component NAMED like a DB component's id must not make
        # the DB component uneditable: exact ids win on every path.
        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="support", instructions="i", model_id="gpt-5.4", publish=True)
        shadow = _StubAgent()
        shadow.id = "code-1"
        shadow.name = "support"
        shadowed = StudioTools(registry=registry, db=db, include_agents=[shadow])
        got = _loads(shadowed.get_component("support"))
        assert got["data"]["id"] == "support"
        out = _loads(shadowed.edit_agent("support", instructions="updated"))
        assert out.get("status") == "edited"
        assert out["data"]["id"] == "support"

    def test_other_owners_draft_row_does_not_block_code_defined_name_read(self, registry, db, tmp_path):
        # The id-first gate probes the DB with the ACTOR'S visibility: a row
        # the actor cannot see must neither block the code-defined name read
        # nor make the response differ from the row not existing at all.
        # Alice's row is a DRAFT here: published, it would be visible to Bob and
        # its exact id would outrank a code-defined display name, which the
        # next test pins.
        from agno.agent import Agent

        owner = StudioTools(registry=registry, db=db)
        owner.create_agent(
            name="support", instructions="i", model_id="gpt-5.4", publish=False, _agno_run_context=_context("alice")
        )
        shadow = Agent(id="code-1", name="support", model=OpenAIResponses(id="gpt-5.4"))
        studio = StudioTools(registry=registry, db=db, include_agents=[shadow])
        with_row = _loads(studio.get_component("support", _agno_run_context=_context("bob")))
        assert with_row["data"]["id"] == "code-1"
        assert with_row["data"]["source"] == "code"
        # Same read against a db that never held the row: identical data.
        clean_db = SqliteDb(id="clean-db", db_file=str(tmp_path / "clean.db"))
        clean = StudioTools(registry=registry, db=clean_db, include_agents=[shadow])
        without_row = _loads(clean.get_component("support", _agno_run_context=_context("bob")))
        assert without_row["data"] == with_row["data"]

    def test_other_owners_published_row_outranks_a_code_defined_display_name(self, registry, db):
        """Publishing changes which tier answers, by the rule that was already
        there: an exact DB id beats a code-defined display NAME. Alice's
        published row is visible to Bob, so its id now wins where a draft's
        would not. A code-defined component with the same *id* still shadows
        the row -- that ordering is untouched."""
        from agno.agent import Agent

        owner = StudioTools(registry=registry, db=db)
        owner.create_agent(
            name="support", instructions="i", model_id="gpt-5.4", publish=True, _agno_run_context=_context("alice")
        )
        shadow = Agent(id="code-1", name="support", model=OpenAIResponses(id="gpt-5.4"))
        studio = StudioTools(registry=registry, db=db, include_agents=[shadow])
        read = _loads(studio.get_component("support", _agno_run_context=_context("bob")))
        assert read["data"]["id"] == "support"
        assert read["data"]["source"] == "db"

    def test_edit_by_display_name_accumulates_drafts_with_versions(self, registry, db):
        # The edit base version must come from the RESOLVED id: a display-name
        # edit picks up the pending draft, not the published config.
        studio = StudioTools(registry=registry, db=db, versions=True)
        studio.create_agent(name="Radar Scout", instructions="original", model_id="gpt-5.4")
        first = _loads(studio.edit_agent("radar-scout", instructions="first-change"))
        assert first.get("status") == "edited"
        second = _loads(studio.edit_agent("Radar Scout", description="second-change"))
        assert second.get("status") == "edited"

        configs = db.list_configs("radar-scout", include_config=True)
        drafts = [c for c in configs if c.get("stage") == "draft"]
        latest = max(drafts, key=lambda c: c["version"])
        assert latest["config"]["instructions"] == "first-change"
        assert latest["config"]["description"] == "second-change"

    def test_studio_instructions_carry_run_guidance(self, registry, db):
        studio = StudioTools(registry=registry, db=db)
        instructions = studio.instructions or ""
        assert "current user" in instructions
        assert "PAUSED" in instructions


class TestDispatchCheckInvariants:
    """Properties every dispatch check has to share.

    Four review rounds found the same shape each time: a rule applied to the
    one place it was reported and not to its siblings. These assert the class,
    so the next sibling cannot be missed quietly."""

    def _walkers(self):
        import inspect

        from agno.tools import studio_runner as module

        return inspect.getsource(module)

    def test_every_graph_walk_shares_one_depth_bound(self):
        # A walk that stops earlier than the gate that admitted the graph
        # reports "nothing wrong" for a graph it never finished reading.
        source = self._walkers()
        assert "depth > 12" not in source, "a walk still carries its own depth bound"
        assert source.count("_GRAPH_DEPTH_CAP") >= 6

    def test_the_depth_bound_refuses_rather_than_returns(self, db):
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.team import Team

        node: Any = Agent(id="leaf", name="Leaf", model=OpenAIResponses(id="gpt-5.4"))
        for index in range(40):
            node = Team(id=f"t{index}", name=f"t{index}", model=OpenAIResponses(id="gpt-5.4"), members=[node])
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db]), db=db, include_teams=[node])
        assert "nests deeper than" in _loads(runner.run_team(node.id, "hi"))["error"]

    def test_shared_member_search_reaches_past_the_old_bound(self):
        from agno.agent import Agent
        from agno.team import Team

        leaf = Agent(id="leaf", name="Leaf", model=OpenAIResponses(id="gpt-5.4"))
        node: Any = Team(id="t0", name="t0", model=OpenAIResponses(id="gpt-5.4"), members=[leaf])
        for index in range(1, 20):
            node = Team(id=f"t{index}", name=f"t{index}", model=OpenAIResponses(id="gpt-5.4"), members=[node])
        assert StudioRunnerTools._shared_registry_instance(node, [leaf]) is leaf

    def test_every_id_map_carries_the_component_type(self):
        # Ids are unique per type only, so an agent and a team may share one.
        from agno.agent import Agent
        from agno.team import Team

        agent = Agent(id="dup", name="AnAgent", model=OpenAIResponses(id="gpt-5.4"))
        team = Team(id="dup", name="ATeam", model=OpenAIResponses(id="gpt-5.4"), members=[agent])
        holder = Team(id="holder", name="holder", model=OpenAIResponses(id="gpt-5.4"), members=[team])
        by_id = StudioRunnerTools._components_by_id(holder)
        assert ("team", "dup") in by_id and ("agent", "dup") in by_id
        assert by_id[("team", "dup")] is team and by_id[("agent", "dup")] is agent

    def test_a_copy_that_changed_behaviour_is_not_faithful(self):
        # Identity is not just the label: a copy answering from another model,
        # under other instructions, or without the tools it had is a different
        # component wearing the right name.
        from agno.agent import Agent
        from agno.tools.calculator import CalculatorTools

        def agent(model_id="gpt-5.4", instructions="ORIGINAL", with_tools=True):
            built = Agent(id="x", name="X", model=OpenAIResponses(id=model_id), instructions=instructions)
            if with_tools:
                built.tools = [CalculatorTools()]
            return built

        original = agent()
        # One dimension differs at a time, so each is asserted on its own
        # rather than riding on another's refusal.
        assert StudioRunnerTools._copy_lost_identity(original, agent(model_id="gpt-4o-mini"))
        assert StudioRunnerTools._copy_lost_identity(original, agent(instructions="REWRITTEN"))
        assert StudioRunnerTools._copy_lost_identity(original, agent(with_tools=False))
        assert not StudioRunnerTools._copy_lost_identity(original, agent())

    def test_the_same_tools_in_another_shape_are_still_the_same_reach(self):
        # A toolkit here and its expanded functions there are one set of tools.
        # Comparing the objects would call a healthy copy degraded, which is
        # the false refusal this check has to avoid.
        from agno.agent import Agent
        from agno.tools.calculator import CalculatorTools
        from agno.tools.function import Function

        toolkit = CalculatorTools()
        held_as_toolkit = Agent(id="x", name="X", model=OpenAIResponses(id="gpt-5.4"), tools=[toolkit])
        held_as_functions = Agent(id="x", name="X", model=OpenAIResponses(id="gpt-5.4"))
        held_as_functions.tools = [Function(name=name) for name in toolkit.functions]
        assert not StudioRunnerTools._copy_lost_identity(held_as_toolkit, held_as_functions)

    def test_a_callable_factory_is_reported_rather_than_silently_skipped(self, db, caplog):
        # members=/tools=/steps= accept a factory the framework resolves per run,
        # so there is nothing to inspect at dispatch and the per-run-copy promise
        # does not reach what it returns. Supported, so not refused -- but said.
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.team import Team

        member = Agent(id="m", name="M", model=OpenAIResponses(id="gpt-5.4"))
        lazy = Team(id="lazy", name="Lazy", model=OpenAIResponses(id="gpt-5.4"), members=lambda: [member])
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db]), db=db, include_teams=[lazy])

        import logging

        agno_logger = logging.getLogger("agno")
        previous_propagate = agno_logger.propagate
        agno_logger.propagate = True
        try:
            with caplog.at_level(logging.WARNING, logger="agno"):
                assert runner._team_for_run("lazy") is not None
        finally:
            agno_logger.propagate = previous_propagate
        assert any("callable members factory" in record.getMessage() for record in caplog.records)

    def test_a_member_is_judged_by_the_rule_a_step_executor_is(self):
        # _member_divergence answered only type/id/name while the executor path
        # asked _copy_lost_identity, so a member could come back stripped of its
        # model and instructions and still read as the member that was asked for.
        from agno.agent import Agent
        from agno.team import Team

        def team_with(member):
            return Team(id="t", name="T", model=OpenAIResponses(id="gpt-5.4"), members=[member])

        original = team_with(Agent(id="m", name="M", model=OpenAIResponses(id="gpt-5.4"), instructions="RULES"))
        degraded = team_with(Agent(id="m", name="M", model=None, instructions=None))
        assert StudioRunnerTools._member_divergence(original, degraded) is not None

        faithful = team_with(Agent(id="m", name="M", model=OpenAIResponses(id="gpt-5.4"), instructions="RULES"))
        assert StudioRunnerTools._member_divergence(original, faithful) is None

    def test_a_wide_graph_is_checked_as_far_as_a_narrow_one(self, db, registry):
        # The reference walk bounded itself by how many components it had seen,
        # which is a breadth counter: a team with more members than the cap
        # stopped checking the rest of them, and the loss below the last member
        # was never reached.
        def store(component_id, component_type, config):
            db.upsert_component(component_id=component_id, component_type=component_type, name=component_id)
            db.upsert_config(component_id=component_id, config=config, stage="published")

        model_config = {"id": "gpt-5.4", "provider": "OpenAI"}
        for index in range(40):
            store(f"a{index}", "agent", {"id": f"a{index}", "name": f"a{index}", "model": model_config})
        store("hidden", "agent", {"id": "hidden", "name": "hidden", "model": model_config, "output_schema": "Report"})
        store(
            "sub",
            "team",
            {"id": "sub", "name": "sub", "model": model_config, "members": [{"type": "agent", "agent_id": "hidden"}]},
        )
        wide = [{"type": "agent", "agent_id": f"a{index}"} for index in range(40)]
        store(
            "wide",
            "team",
            {
                "id": "wide",
                "name": "wide",
                "model": model_config,
                "members": wide + [{"type": "team", "team_id": "sub"}],
            },
        )
        store(
            "narrow",
            "team",
            {
                "id": "narrow",
                "name": "narrow",
                "model": model_config,
                "members": [{"type": "agent", "agent_id": "a0"}, {"type": "team", "team_id": "sub"}],
            },
        )

        runner = StudioRunnerTools(registry=registry, db=db)
        # The same nested loss, once behind 40 siblings and once behind one.
        assert "Report" in _loads(runner.run_team("narrow", "hi"))["error"]
        assert "Report" in _loads(runner.run_team("wide", "hi"))["error"]

    def test_a_registered_id_only_excuses_the_type_that_registered_it(self, db, registry):
        # A reference resolved from the registry is not judged against a stored
        # config it was never built from. Keyed by bare id, an agent named 'dup'
        # excused a stored TEAM called 'dup' from being checked at all.
        from agno.agent import Agent

        registry.agents = [Agent(id="dup", name="RegisteredAgent", model=OpenAIResponses(id="gpt-5.4"))]
        model_config = {"id": "gpt-5.4", "provider": "OpenAI"}
        for component_id, component_type, config in (
            ("inner", "agent", {"id": "inner", "name": "inner", "model": model_config, "output_schema": "Report"}),
            (
                "dup",
                "team",
                {
                    "id": "dup",
                    "name": "DupTeam",
                    "model": model_config,
                    "members": [{"type": "agent", "agent_id": "inner"}],
                },
            ),
            (
                "outer",
                "team",
                {
                    "id": "outer",
                    "name": "outer",
                    "model": model_config,
                    "members": [{"type": "team", "team_id": "dup"}],
                },
            ),
        ):
            db.upsert_component(component_id=component_id, component_type=component_type, name=component_id)
            db.upsert_config(component_id=component_id, config=config, stage="published")

        assert "Report" in _loads(StudioRunnerTools(registry=registry, db=db).run_team("outer", "hi"))["error"]

    def test_a_tool_bound_from_another_toolkit_is_refused(self, db):
        """A serialized tool carries the toolkit that owned it. When that
        toolkit is gone, rehydration binds a same-named function from a
        different one and keeps the recorded owning_toolkit, so the component
        executes someone else's code under the right name. Same-named members
        are ordinary -- search, lookup, run -- so this is not an exotic case."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.tools.toolkit import Toolkit

        class Alpha(Toolkit):
            def __init__(self):
                super().__init__(name="alpha_tools", tools=[self.lookup])

            def lookup(self) -> str:
                """Look up."""
                return "ALPHA"

        class Beta(Toolkit):
            def __init__(self):
                super().__init__(name="beta_tools", tools=[self.lookup])

            def lookup(self) -> str:
                """Look up."""
                return "BETA"

        Agent(id="tooled", name="Tooled", model=OpenAIResponses(id="gpt-5.4"), tools=[Alpha()]).save(db=db)

        substitute = Registry(name="R", dbs=[db], models=[OpenAIResponses(id="gpt-5.4")], tools=[Beta()])
        error = _loads(StudioRunnerTools(registry=substitute, db=db).run_agent("tooled", "hi"))["error"]
        assert "another toolkit" in error and "alpha_tools.lookup" in error

        # The toolkit that was recorded still dispatches, and runs its own code.
        intact = Registry(name="R", dbs=[db], models=[OpenAIResponses(id="gpt-5.4")], tools=[Alpha()])
        dispatched = StudioRunnerTools(registry=intact, db=db)._agent_for_run("tooled")
        assert dispatched is not None
        assert dispatched.tools[0].entrypoint() == "ALPHA"

    def test_a_resolved_db_that_routes_elsewhere_is_refused(self, db, registry, tmp_path, caplog):
        """A stored db is rebuilt from its own config, resolved from the
        registry by id, or replaced by the catalog db -- and only the first
        applies the table overrides the component declared. A registry instance
        is used as it was registered, so a component asking for isolated tables
        can be dispatched onto shared ones. Checked against the db the
        component actually holds, for every component type."""
        from agno.db.json import JsonDb

        registered = JsonDb(id="tenant-json", db_path=str(tmp_path / "tenant"), session_table="shared_sessions")
        registry.dbs = [db, registered]
        model_config = {"name": "OpenAIResponses", "id": "gpt-5.4", "provider": "OpenAI"}
        routing = {"id": "tenant-json", "session_table": "isolated_sessions"}
        for component_id, component_type, extra in (
            ("a1", "agent", {}),
            ("t1", "team", {"members": [{"type": "agent", "agent_id": "a1"}]}),
            ("w1", "workflow", {"steps": [{"name": "s", "agent_id": "a1"}]}),
        ):
            config = {"id": component_id, "name": component_id, "model": model_config, "db": dict(routing)}
            config.update(extra)
            db.upsert_component(component_id=component_id, component_type=component_type, name=component_id)
            db.upsert_config(component_id=component_id, config=config, stage="published")

        runner = StudioRunnerTools(registry=registry, db=db)
        assert "routes differently" in _loads(runner.run_agent("a1", "hi"))["error"]
        assert "routes differently" in _loads(runner.run_team("t1", "hi"))["error"]
        assert "routes differently" in _loads(runner.run_workflow("w1", "hi"))["error"]

        # Registered as declared, so nothing is redirected and it runs.
        registry.dbs = [db, JsonDb(id="tenant-json", db_path=str(tmp_path / "ok"), session_table="isolated_sessions")]
        assert StudioRunnerTools(registry=registry, db=db)._agent_for_run("a1") is not None

    def test_a_declared_db_that_resolves_to_nothing_is_refused(self, db, registry):
        """Comparing a declared db against an absent one finds no differing
        keys, so the loudest mismatch read as a match. A referenced member or
        step executor is what reaches this: the loaders hand the dispatched
        component the catalog db, and nothing backfills a nested one."""
        model_config = {"name": "OpenAIResponses", "id": "gpt-5.4", "provider": "OpenAI"}
        for component_id, component_type, extra in (
            ("member", "agent", {"db": {"type": "redis", "id": "ghost-db"}}),
            ("crew", "team", {"members": [{"type": "agent", "agent_id": "member"}]}),
            ("flow", "workflow", {"steps": [{"name": "s", "agent_id": "member"}]}),
        ):
            config = {"id": component_id, "name": component_id, "model": model_config}
            config.update(extra)
            db.upsert_component(component_id=component_id, component_type=component_type, name=component_id)
            db.upsert_config(component_id=component_id, config=config, stage="published")

        runner = StudioRunnerTools(registry=registry, db=db)
        for component_id, tool in (("crew", runner.run_team), ("flow", runner.run_workflow)):
            error = _loads(tool(component_id, "hi")).get("error", "")
            # On this branch member hydration backfills the caller db, so the
            # walk can see the ghost declaration as a redirection instead of a
            # void. Either way the dispatch refuses and names the member.
            assert "no db resolved" in error or "routes differently" in error, component_id
            assert "member" in error, component_id

    def test_branch_pins_pair_each_occurrence_with_its_own_config(self, db, registry):
        """Two branches pin the same child id at different versions. The walk
        must pair each rebuilt branch object with the config version its own
        branch-qualified link pinned: collapsed by id, the v1 branch (which
        declares a parser model nothing reconstructs) was validated against
        the v2 config and dispatched degraded."""
        from agno.agent import Agent
        from agno.workflow.condition import Condition
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        model = OpenAIResponses(id="gpt-5.4")
        rich = Agent(id="shared-agent", name="A", model=model, parser_model=OpenAIResponses(id="gpt-5.5"))
        plain = Agent(id="shared-agent", name="A", model=model)
        Workflow(
            id="branch-workflow",
            name="Branch workflow",
            steps=[
                Condition(
                    name="branch",
                    evaluator=True,
                    steps=[Step(step_id="aaa-rich", name="rich", agent=rich)],
                    else_steps=[Step(step_id="zzz-plain", name="plain", agent=plain)],
                )
            ],
        ).save(db=db)

        runner = StudioRunnerTools(registry=registry, db=db)
        error = _loads(runner.run_workflow("branch-workflow", "hi")).get("error", "")
        assert "parser_model" in error
        assert "shared-agent" in error

    def test_branch_pins_catch_a_redirected_db_before_any_write(self, db, registry, tmp_path):
        """The isolated branch's agent declares tenant tables the registry's
        shared instance does not route to. Collapsed by id, only the shared
        occurrence was compared, the dispatch completed and the isolated
        branch's session landed in the shared table."""
        from agno.agent import Agent
        from agno.db.json import JsonDb
        from agno.workflow.condition import Condition
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        isolated = JsonDb(id="tenant-json", db_path=str(tmp_path / "isolated"), session_table="isolated_sessions")
        shared = JsonDb(id="tenant-json", db_path=str(tmp_path / "shared"), session_table="shared_sessions")
        registry.dbs = [db, shared]
        model = OpenAIResponses(id="gpt-5.4")
        Workflow(
            id="tenant-workflow",
            name="Tenant workflow",
            steps=[
                Condition(
                    name="branch",
                    evaluator=True,
                    steps=[
                        Step(
                            step_id="aaa-isolated",
                            name="isolated",
                            agent=Agent(id="tenant-agent", name="A", model=model, db=isolated),
                        )
                    ],
                    else_steps=[
                        Step(
                            step_id="zzz-shared",
                            name="shared",
                            agent=Agent(id="tenant-agent", name="A", model=model, db=shared),
                        )
                    ],
                )
            ],
        ).save(db=db)

        runner = StudioRunnerTools(registry=registry, db=db)
        error = _loads(runner.run_workflow("tenant-workflow", "hi")).get("error", "")
        assert "routes differently" in error and "session_table" in error
        assert shared.get_sessions() in ([], ([], 0))
        assert isolated.get_sessions() in ([], ([], 0))

    def test_a_code_only_allowlist_is_listable_without_a_database(self):
        """An allowlist runs without a database, so it has to be findable
        without one: the caller is told to list first and run by id."""
        from agno.agent import Agent
        from agno.registry import Registry

        coded = Agent(id="helper", name="Helper", model=OpenAIResponses(id="gpt-5.4"))
        runner = StudioRunnerTools(registry=Registry(name="R"), include_agents=[coded])

        listing = _loads(runner.list_agents())
        assert listing["agents"] == [{"id": "helper", "name": "Helper", "description": None}]
        assert runner._agent_for_run("helper") is not None

        # With nothing admitted and no database there is genuinely nothing to
        # report, and saying so beats an empty list.
        assert "error" in _loads(StudioRunnerTools(registry=Registry(name="R")).list_agents())

    def test_an_edit_does_not_delete_what_the_rebuild_could_not_restore(self, db, registry):
        """An edit works on a rebuilt component, so anything from_dict cannot
        restore is already gone by the time the edit runs. Resaving would
        delete a declaration the edit never mentioned -- and quietly lift the
        refusal that declaration causes."""
        from agno.agent import Agent

        Agent(
            id="rich",
            name="Rich",
            model=OpenAIResponses(id="gpt-5.4"),
            parser_model=OpenAIResponses(id="o3-deep"),
        ).save(db=db)

        runner = StudioRunnerTools(registry=registry, db=db)
        assert "parser_model" in _loads(runner.run_agent("rich", "hi"))["error"]

        studio = StudioTools(registry=registry, db=db)
        assert "error" not in _loads(studio.edit_agent("rich", description="an unrelated change"))

        stored = db.get_config(component_id="rich") or {}
        assert (stored.get("config") or {}).get("parser_model") is not None
        assert "parser_model" in _loads(runner.run_agent("rich", "hi"))["error"]

    def test_an_edit_refuses_rather_than_guessing_when_it_cannot_read_the_original(self, db, registry):
        """A read that fails is not evidence there was nothing to carry. Taking
        it as an empty set publishes an edit that deletes the declaration and
        lifts the refusal it causes, so the failure has to reach the caller."""
        from agno.agent import Agent

        Agent(
            id="rich",
            name="Rich",
            model=OpenAIResponses(id="gpt-5.4"),
            reasoning_model=OpenAIResponses(id="o3-deep"),
        ).save(db=db)

        studio = StudioTools(registry=registry, db=db)
        original = studio._runner_tools._load_config_row_from_db
        calls = {"count": 0}

        def failing(component_id, **kwargs):
            calls["count"] += 1
            if calls["count"] > 1 and component_id == "rich":
                raise RuntimeError("transient db failure")
            return original(component_id, **kwargs)

        studio._runner_tools._load_config_row_from_db = failing  # type: ignore[method-assign]
        result = _loads(studio.edit_agent("rich", description="an unrelated change"))
        studio._runner_tools._load_config_row_from_db = original  # type: ignore[method-assign]

        assert "error" in result
        stored = (db.get_config(component_id="rich") or {}).get("config") or {}
        assert stored.get("reasoning_model") is not None

    def test_a_teams_reasoning_model_survives_save_and_rebuild(self, db, registry):
        """The declaration is serialized at save time and reconstructed on
        rebuild, so the dispatched team answers through the pipeline it was
        configured for instead of silently dropping the reasoning stage."""
        from agno.agent import Agent
        from agno.team import Team

        Team(
            id="crew",
            name="Crew",
            model=OpenAIResponses(id="gpt-5.4"),
            members=[Agent(id="m", name="M", model=OpenAIResponses(id="gpt-5.4"))],
            reasoning_model=OpenAIResponses(id="o3-deep"),
        ).save(db=db)

        stored = (db.get_config(component_id="crew") or {}).get("config") or {}
        assert stored.get("reasoning_model") is not None
        rebuilt = StudioRunnerTools(registry=registry, db=db)._team_for_run("crew")
        assert rebuilt is not None
        assert getattr(rebuilt.reasoning_model, "id", None) == "o3-deep"

        # A team that declares none is untouched.
        Team(
            id="plain",
            name="Plain",
            model=OpenAIResponses(id="gpt-5.4"),
            members=[Agent(id="m2", name="M2", model=OpenAIResponses(id="gpt-5.4"))],
        ).save(db=db)
        assert StudioRunnerTools(registry=registry, db=db)._team_for_run("plain") is not None

    def test_a_name_cannot_reach_a_component_its_id_shadows(self, db, registry):
        """An exact id resolves to the code component and the listing shows
        only that one, so letting the display name reach the stored component
        behind it makes one id mean two things depending on spelling -- and
        runs something that was never discoverable."""
        from agno.agent import Agent

        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="Database Target", instructions="i", model_id="gpt-5.4", publish=True)
        runner = StudioRunnerTools(
            registry=registry,
            db=db,
            include_agents=[Agent(id="database-target", name="Code Target", model=OpenAIResponses(id="gpt-5.4"))],
        )

        assert "names the stored agent" in _loads(runner.run_agent("Database Target", "hi"))["error"]
        # The id runs the component the listing advertises...
        assert runner._agent_for_run("database-target").name == "Code Target"
        # ...and reads still reach the stored one, which is how it gets fixed.
        assert runner._find_agent("Database Target").name == "Database Target"

        # An unshadowed name is untouched.
        studio.create_agent(name="Solo", instructions="i", model_id="gpt-5.4", publish=True)
        assert runner._agent_for_run("Solo") is not None

    def test_total_counts_a_shadowed_row_beyond_the_page(self, db, registry):
        """The overlap is counted against the whole table: a shadowed row past
        the cap is still one component, and counting only the returned page
        inflated the total."""
        from agno.agent import Agent

        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="shadowed", instructions="i", model_id="gpt-5.4")
        for index in range(4):
            studio.create_agent(name=f"other{index}", instructions="i", model_id="gpt-5.4")

        runner = StudioRunnerTools(
            registry=registry,
            db=db,
            list_limit=2,
            include_agents=[Agent(id="shadowed", name="code-shadowed", model=OpenAIResponses(id="gpt-5.4"))],
        )
        listing = _loads(runner.list_agents())
        assert listing["total"] == 5

    def test_a_component_without_a_db_does_not_claim_to_declare_one(self, db, registry, caplog):
        model_config = {"name": "OpenAIResponses", "id": "gpt-5.4", "provider": "OpenAI"}
        db.upsert_component(component_id="plain", component_type="agent", name="plain")
        db.upsert_config(
            component_id="plain", config={"id": "plain", "name": "plain", "model": model_config}, stage="published"
        )

        with caplog.at_level("WARNING"):
            assert StudioRunnerTools(registry=registry, db=db)._agent_for_run("plain") is not None
        assert not any("declares a db" in record.message for record in caplog.records)

    def test_a_shadowed_id_is_one_component_not_two(self, db, registry):
        """A code component shadows the stored one it shares an id with at
        dispatch, so the pair is one component to run rather than two to
        count."""
        from agno.agent import Agent

        studio = StudioTools(registry=registry, db=db)
        studio.create_agent(name="dup", instructions="i", model_id="gpt-5.4")

        runner = StudioRunnerTools(
            registry=registry,
            db=db,
            include_agents=[Agent(id="dup", name="dup-in-code", model=OpenAIResponses(id="gpt-5.4"))],
        )
        listing = _loads(runner.list_agents())
        assert [entry["id"] for entry in listing["agents"]] == ["dup"]
        assert listing["count"] == 1 and listing["total"] == 1
        # The code component is the one that runs, so it is the one listed.
        assert listing["agents"][0]["name"] == "dup-in-code"

    def test_a_nested_members_lost_model_is_refused_where_it_happened(self, db, registry):
        """A member declares its own models, so the loss belongs to the member
        rather than only to the component the caller named."""
        model_config = {"name": "OpenAIResponses", "id": "gpt-5.4", "provider": "OpenAI"}
        for component_id, component_type, extra in (
            ("member", "agent", {"parser_model": {"id": "o3-deep", "provider": "OpenAI"}}),
            ("crew", "team", {"members": [{"type": "agent", "agent_id": "member"}]}),
        ):
            config = {"id": component_id, "name": component_id, "model": model_config}
            config.update(extra)
            db.upsert_component(component_id=component_id, component_type=component_type, name=component_id)
            db.upsert_config(component_id=component_id, config=config, stage="published")

        error = _loads(StudioRunnerTools(registry=registry, db=db).run_team("crew", "hi"))["error"]
        assert "parser_model" in error and "member" in error

    def test_a_declared_model_that_cannot_be_rebuilt_is_refused(self, db, registry):
        """A parser or output model is serialized and never read back, so a
        component declaring one always answers through a different pipeline
        than it was configured for; dispatch refuses instead of succeeding
        some other way. reasoning_model reconstructs now and dispatches with
        the pipeline it declared."""
        from agno.agent import Agent

        Agent(
            id="rich",
            name="Rich",
            model=OpenAIResponses(id="gpt-5.4"),
            parser_model=OpenAIResponses(id="o3-deep"),
        ).save(db=db)

        runner = StudioRunnerTools(registry=registry, db=db)
        assert "parser_model" in _loads(runner.run_agent("rich", "hi"))["error"]

        # Reads and edits still load it, so the declaration stays repairable.
        assert runner._find_agent("rich") is not None

        # A reasoning declaration rebuilds instead of refusing.
        Agent(
            id="reasoner",
            name="Reasoner",
            model=OpenAIResponses(id="gpt-5.4"),
            reasoning_model=OpenAIResponses(id="o3-deep"),
        ).save(db=db)
        reasoning_agent = runner._agent_for_run("reasoner")
        assert reasoning_agent is not None
        assert getattr(reasoning_agent.reasoning_model, "id", None) == "o3-deep"

        # A component declaring none of them is untouched.
        Agent(id="plain", name="Plain", model=OpenAIResponses(id="gpt-5.4")).save(db=db)
        assert runner._agent_for_run("plain") is not None

    def test_an_anonymous_caller_is_not_written_into_the_targets_user(self, db):
        """The module promises per-user state lands on the human who asked and
        never on a service default. Passing None for a caller that HAS a context
        but no user is indistinguishable from passing no override, so the target
        fell back to its own configured user_id and the anonymous run was
        written into that user's memory."""
        from agno.agent import Agent
        from agno.registry import Registry

        owned = Agent(id="svc", name="Svc", model=OpenAIResponses(id="gpt-5.4"), user_id="service-default")
        unowned = Agent(id="plain", name="Plain", model=OpenAIResponses(id="gpt-5.4"))
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db]), db=db, include_agents=[owned, unowned])
        anonymous = RunContext(run_id="r1", session_id="s1", user_id=None)

        error = _loads(runner.run_agent("svc", "hi", _agno_run_context=anonymous)).get("error", "")
        assert "no user" in error and "service-default" in error

        # The three neighbouring cases must still run. A target with no user of
        # its own has nothing to capture the run; a caller with no context at
        # all is not claiming to be anyone, so the component's own
        # configuration is the only identity there is.
        assert runner._caller_user_id(anonymous, unowned) is None
        assert runner._caller_user_id(None, owned) is None
        assert runner._caller_user_id(RunContext(run_id="r", session_id="s", user_id="alice"), owned) == "alice"

    def test_a_copy_answering_from_another_provider_is_not_faithful(self):
        """Two providers share a model id readily, so comparing the id alone let
        a copy answer from a different pipeline under the right name."""
        from agno.agent import Agent
        from agno.models.openai import OpenAIChat

        original = Agent(id="x", name="X", model=OpenAIResponses(id="gpt-5.4"))
        swapped = Agent(id="x", name="X", model=OpenAIChat(id="gpt-5.4"))
        assert StudioRunnerTools._copy_lost_identity(original, swapped)

        same = Agent(id="x", name="X", model=OpenAIResponses(id="gpt-5.4"))
        assert not StudioRunnerTools._copy_lost_identity(original, same)

        # Connection settings are deliberately not compared: they are never
        # serialized, so every DB-loaded component would be refused (#9420).
        without_endpoint = Agent(id="x", name="X", model=OpenAIResponses(id="gpt-5.4"))
        with_endpoint = Agent(
            id="x", name="X", model=OpenAIResponses(id="gpt-5.4", base_url="https://private.internal/v1")
        )
        assert not StudioRunnerTools._copy_lost_identity(with_endpoint, without_endpoint)

    def test_dispatch_refuses_a_db_it_would_redirect_but_not_one_that_matches(self, db):
        """A declared db that cannot be rebuilt falls back to the catalog db.
        When that is a different store the component's sessions and memory
        durably land somewhere other than configured, which the caller cannot
        see from the answer it gets. Refusing every fallback was tried and
        reverted -- it makes each adapter whose connection cannot serialize
        undispatchable -- so only a genuine mismatch is refused."""
        model_config = {"name": "OpenAIResponses", "id": "gpt-5.4", "provider": "OpenAI"}
        for component_id, db_config in (
            ("elsewhere", {"type": "redis", "id": "tenant-private"}),
            ("retabled", {"id": db.id, "session_table": "somewhere_else"}),
            ("matching", {"id": db.id}),
        ):
            db.upsert_component(component_id=component_id, component_type="agent", name=component_id)
            db.upsert_config(
                component_id=component_id,
                stage="published",
                config={"id": component_id, "model": model_config, "db": db_config},
            )

        runner = StudioRunnerTools(db=db)
        error = _loads(runner.run_agent("elsewhere", "hi")).get("error", "")
        assert "somewhere other than configured" in error
        # The catalog can now supply its own connection for an override.
        retabled = runner._agent_for_run("retabled")
        assert retabled.db.session_table_name == "somewhere_else"
        assert retabled.db.db_engine is db.db_engine

        # The one that names the db it would actually get still dispatches --
        # that is what keeps the unserializable adapters working.
        assert runner._agent_for_run("matching") is not None

        # And a read still loads either way, so the reference stays repairable.
        assert runner._find_agent("elsewhere") is not None

    def test_a_tool_is_refused_for_what_it_lost_not_for_being_declared(self, db):
        # Not every serialized tool needs the registry: a provider-native tool
        # and an external_execution one carry themselves. Refusing because the
        # config declares tools at all would refuse those for what their
        # neighbours need, so the refusal has to come from comparing what came
        # back against what was declared -- and to name it.
        model_config = {"id": "gpt-5.4", "provider": "OpenAI"}
        db.upsert_component(component_id="armed", component_type="agent", name="armed")
        db.upsert_config(
            component_id="armed",
            stage="published",
            config={"id": "armed", "name": "armed", "model": model_config, "tools": [{"name": "calculator"}]},
        )

        error = _loads(StudioRunnerTools(db=db).run_agent("armed", "hi"))["error"]
        # The honest check names what was lost; the blanket pre-guard could only
        # say the config mentioned tools.
        assert "calculator" in error or "1 of 1" in error

    def test_no_reference_walk_reads_the_callers_own_data(self):
        # A step carries free-form user JSON beside its own fields. A walk over
        # every value reads a key named agent_id there as a graph reference.
        from agno.tools.studio_runner import (
            _component_references,
            _references_executors,
            _references_idless_components,
        )

        noisy = {
            "steps": [
                {
                    "name": "s",
                    "agent_id": "real",
                    "human_review": {
                        "user_input_schema": [{"agent_id": "NOISE", "team_id": None, "executor_ref": "NOISE"}]
                    },
                }
            ]
        }
        assert _component_references("workflow", noisy) == [("agent", "real")]
        assert not _references_executors("workflow", noisy)
        assert not _references_idless_components("workflow", noisy)

        # The same walks must still see what a step really declares.
        real = {"steps": [{"name": "s", "steps": [{"name": "n", "team_id": "crew", "executor_ref": "fn"}]}]}
        assert _component_references("workflow", real) == [("team", "crew")]
        assert _references_executors("workflow", real)


class TestSubSessionDerivation:
    """The derived id keys one session per component per calling conversation, so
    it has to be stable, injective and bounded."""

    def test_same_caller_and_component_reuse_one_session(self):
        assert _sub_session("agent", "a1") == _sub_session("agent", "a1")

    def test_caller_component_and_type_each_change_the_session(self):
        base = _sub_session("agent", "a1")
        assert base != _sub_session("agent", "a1", caller_session="other-sess")
        assert base != _sub_session("agent", "a2")
        # Ids are unique per type only, so an agent and a team sharing one id must
        # not share a session row.
        assert base != _sub_session("team", "a1")

    def test_delimiter_in_a_part_cannot_forge_another_pair(self):
        # Joining is not injective once a part can contain the delimiter, and a
        # runner dispatched by a runner produces exactly that. Joined, both of
        # these would read "a--agent--b--agent--c" and each component would load
        # the other's history.
        assert _sub_session("agent", "c", caller_session="a--agent--b") != _sub_session(
            "agent", "b--agent--c", caller_session="a"
        )

    def test_length_is_bounded_however_long_the_inputs(self):
        # MySQL and SingleStore cap session_id at 128 characters, and nested
        # dispatch grows a joined id without limit.
        derived = _sub_session("workflow", "w" * 4000, caller_session="s" * 4000)
        assert derived is not None and len(derived) <= 128

    def test_sessionless_caller_gets_no_session(self):
        assert StudioRunnerTools._sub_session_id(None, "agent", "a1") is None
        assert StudioRunnerTools._sub_session_id(_context(session_id=""), "agent", "a1") is None

    def test_two_users_on_one_caller_session_get_their_own(self):
        # Two people can share a caller session -- a team channel, a shared
        # assistant -- and the target must not hand them one conversation.
        alice = RunContext(run_id="r1", session_id="shared", user_id="alice")
        bob = RunContext(run_id="r2", session_id="shared", user_id="bob")
        assert StudioRunnerTools._sub_session_id(alice, "agent", "a1") != StudioRunnerTools._sub_session_id(
            bob, "agent", "a1"
        )

    def test_an_anonymous_caller_cannot_be_impersonated(self):
        # The sentinel standing in for "no user" has to be one no real user id
        # can spell, or naming yourself after it would take over that session.
        anonymous = RunContext(run_id="r1", session_id="shared", user_id=None)
        impostor = RunContext(run_id="r2", session_id="shared", user_id="anonymous")
        assert StudioRunnerTools._sub_session_id(anonymous, "agent", "a1") != StudioRunnerTools._sub_session_id(
            impostor, "agent", "a1"
        )

    def test_derivation_is_frozen(self):
        # The derived id is persisted in session rows, so a change to the
        # derivation orphans every existing sub-session. This literal is the
        # contract: sha256 of the length-prefixed parts (caller session, caller
        # user, component type, component id), first 32 hex chars, prefixed
        # with the component type.
        assert _sub_session("agent", "a1") == "agent-f6767baa5b7618d17f8691ef84c1b2fb"


class TestResultMedia:
    def test_response_audio_is_reported(self):
        """A voice run puts its whole answer in response_audio and leaves content
        empty. Without this the result reads as a successful run that said nothing."""

        class _VoiceRunOutput:
            run_id = "run-v"
            session_id = "sub-sess-v"
            status = RunStatus.completed
            content = None
            response_audio = object()

        payload = _loads(StudioRunnerTools._run_payload("agent_id", "voice", _VoiceRunOutput()))
        assert payload["status"] == "COMPLETED"
        assert payload["media"] == {"response_audio": 1}

    def test_no_media_key_when_the_run_produced_none(self):
        payload = _loads(StudioRunnerTools._run_payload("agent_id", "stub", _StubRunOutput()))
        assert "media" not in payload


class TestMemberIsolation:
    def test_member_without_deep_copy_is_shared_by_design(self, db):
        # A remote proxy holds no per-run state, so Team.deep_copy shares it.
        # The dispatch guard must not read that as a failed copy.
        from agno.agent.agent import Agent as AgentClass
        from agno.agent.remote import RemoteAgent
        from agno.team.team import Team as TeamClass

        remote = RemoteAgent(base_url="http://remote:7777", agent_id="explorer", timeout=60.0)
        local = AgentClass(id="summarizer", name="Summarizer", model=OpenAIResponses(id="gpt-5.4"))
        team = TeamClass(
            id="distributed-crew", name="Distributed Crew", model=OpenAIResponses(id="gpt-5.4"), members=[local, remote]
        )

        fresh = StudioRunnerTools._fresh_copy(team)
        assert fresh is not team
        assert fresh.members[1] is remote

    def test_shared_member_nested_in_a_team_of_teams_refuses_dispatch(self, db):
        # An inner team whose own member copy failed comes back as a new object
        # holding the shared grandchild, so the check has to descend.
        from agno.agent.agent import Agent as AgentClass
        from agno.team.team import Team as TeamClass

        class _UncopyableAgent(AgentClass):
            def __init__(self, topic, **kwargs):
                self.topic = topic
                super().__init__(**kwargs)

        grandchild = _UncopyableAgent("ai", id="grandchild", name="Grandchild", model=OpenAIResponses(id="gpt-5.4"))
        inner = TeamClass(id="inner", name="Inner", model=OpenAIResponses(id="gpt-5.4"), members=[grandchild])
        outer = TeamClass(id="outer", name="Outer", model=OpenAIResponses(id="gpt-5.4"), members=[inner])

        out = _loads(StudioRunnerTools(db=db, include_teams=[outer]).run_team("outer", "hi"))
        assert "still shares member 'grandchild'" in out["error"]

    def test_healthy_nested_team_dispatches(self, db):
        from agno.agent.agent import Agent as AgentClass
        from agno.team.team import Team as TeamClass

        grandchild = AgentClass(id="gc", name="GC", model=OpenAIResponses(id="gpt-5.4"))
        inner = TeamClass(id="inner-ok", name="Inner Ok", model=OpenAIResponses(id="gpt-5.4"), members=[grandchild])
        outer = TeamClass(id="outer-ok", name="Outer Ok", model=OpenAIResponses(id="gpt-5.4"), members=[inner])

        fresh = StudioRunnerTools._fresh_copy(outer)
        assert fresh.members[0].members[0] is not grandchild


class TestIncludeAllComponents:
    """run_* dispatch what list_* report. Code-defined components arrive through
    the registry, which is passed so persisted components can rehydrate, so
    running them is opt-in."""

    @pytest.fixture
    def registry_with_agent(self, db):
        from agno.registry import Registry

        return Registry(name="R", dbs=[db], agents=[_StubAgent()])

    def test_registry_component_is_not_listed(self, registry_with_agent, db):
        runner = StudioRunnerTools(registry=registry_with_agent, db=db)
        assert _loads(runner.list_agents())["agents"] == []

    def test_registry_component_is_refused_by_default(self, registry_with_agent, db):
        runner = StudioRunnerTools(registry=registry_with_agent, db=db)
        error = _loads(runner.run_agent("stub", "hi", _agno_run_context=_context()))["error"]
        assert "include_all_components" in error
        assert registry_with_agent.agents[0].seen is None  # never dispatched

    def test_flag_admits_the_registry_component(self, registry_with_agent, db):
        runner = StudioRunnerTools(registry=registry_with_agent, db=db, include_all_components=True)
        assert _loads(runner.run_agent("stub", "hi", _agno_run_context=_context()))["agent_id"] == "stub"
        assert registry_with_agent.agents[0].seen is not None

    def test_explicit_list_needs_no_flag(self, db):
        # Passing the component IS the allowlist.
        runner = StudioRunnerTools(db=db, include_agents=[_StubAgent()])
        assert _loads(runner.run_agent("stub", "hi", _agno_run_context=_context()))["agent_id"] == "stub"

    def test_reads_still_see_the_registry_component(self, registry_with_agent, db):
        # Only dispatch is gated; get/edit/member resolution keep the full set.
        runner = StudioRunnerTools(registry=registry_with_agent, db=db)
        assert runner._find_agent("stub") is registry_with_agent.agents[0]
        assert runner._find_agent("stub", for_dispatch=True) is None

    def test_studio_tools_keeps_its_reach(self, registry_with_agent, db):
        # StudioTools holds the registry as its build palette, so its run_* are unchanged.
        assert StudioTools(registry=registry_with_agent, db=db)._runner_tools.include_all_components is True


class TestPartialRegistryFailsClosed:
    """A registry that is present but incomplete degrades silently in from_dict:
    an unresolved tool binds to entrypoint=None, a missing schema is deleted."""

    def _config(self, **overrides):
        config = {"id": "rep", "name": "Rep", "instructions": "help"}
        config.update(overrides)
        return config

    def test_unresolved_tool_refuses_dispatch(self, db):
        from agno.tools.function import Function

        component = type("C", (), {"tools": [Function(name="secret_tool", entrypoint=None)]})()
        with pytest.raises(Exception) as excinfo:
            StudioRunnerTools(db=db)._require_faithful_rebuild(
                component, self._config(tools=[{"name": "secret_tool"}]), "agent", "rep"
            )
        assert "secret_tool" in str(excinfo.value)

    def test_dropped_knowledge_refuses_dispatch(self, db):
        component = type("C", (), {"knowledge": None})()
        with pytest.raises(Exception) as excinfo:
            StudioRunnerTools(db=db)._require_faithful_rebuild(
                component, self._config(knowledge={"name": "handbook"}), "agent", "rep"
            )
        assert "handbook" in str(excinfo.value)

    def test_dropped_output_schema_refuses_dispatch(self, db):
        component = type("C", (), {"output_schema": None})()
        with pytest.raises(Exception) as excinfo:
            StudioRunnerTools(db=db)._require_faithful_rebuild(
                component, self._config(output_schema="Report"), "agent", "rep"
            )
        assert "Report" in str(excinfo.value)

    def test_inline_dict_schema_is_not_a_registry_reference(self, db):
        # Only the string form is a reference; an inline schema carries itself.
        component = type("C", (), {"output_schema": None})()
        StudioRunnerTools(db=db)._require_faithful_rebuild(
            component, self._config(output_schema={"type": "object"}), "agent", "rep"
        )

    def test_faithful_rebuild_passes(self, db):
        from agno.tools.function import Function

        component = type(
            "C",
            (),
            {"tools": [Function(name="ok", entrypoint=lambda: None)], "knowledge": object(), "output_schema": dict},
        )()
        StudioRunnerTools(db=db)._require_faithful_rebuild(
            component,
            self._config(tools=[{"name": "ok"}], knowledge={"name": "kb"}, output_schema="Report"),
            "agent",
            "rep",
        )

    def test_dispatch_of_a_stored_component_refuses_on_a_partial_registry(self, db):
        """End to end through run_agent, so the check is wired into the load path and
        not merely available: a tool-bearing component built against a full registry
        must refuse to run against one that lost the tool, while reads keep working."""
        from agno.registry import Registry
        from agno.tools.calculator import CalculatorTools

        full = Registry(name="full", dbs=[db], models=[OpenAIResponses(id="gpt-5.4")], tools=[CalculatorTools()])
        StudioTools(registry=full, db=db, default_model_id="gpt-5.4").create_agent(
            name="Calc Agent", instructions="math", model_id="gpt-5.4", tool_names=["calculator"], publish=True
        )

        partial = Registry(name="partial", dbs=[db], models=[OpenAIResponses(id="gpt-5.4")])
        error = _loads(
            StudioRunnerTools(registry=partial, db=db).run_agent("calc-agent", "2+2", _agno_run_context=_context())
        )["error"]
        assert "calc-agent" in error and "registry" in error

        # The component stays loadable and repairable on the same partial registry.
        assert _loads(StudioTools(registry=partial, db=db).get_component("calc-agent"))["data"]["id"] == "calc-agent"

    def test_a_component_without_registry_references_is_unaffected(self, db):
        from agno.registry import Registry

        registry = Registry(name="r", dbs=[db], models=[OpenAIResponses(id="gpt-5.4")])
        StudioTools(registry=registry, db=db, default_model_id="gpt-5.4").create_agent(
            name="Plain", instructions="hi", model_id="gpt-5.4", publish=True
        )
        assert StudioRunnerTools(registry=registry, db=db)._find_agent("plain", for_dispatch=True) is not None


class TestMemberStructureFidelity:
    """Whether a member is aliased is _shared_member's question (TestMemberIsolation).
    This is the other half: whether the copy holds the same members at all."""

    def test_swapped_member_is_refused(self):
        from agno.agent import Agent
        from agno.team import Team

        class SwapsMember(Team):
            def deep_copy(self, **kwargs):
                return SwapsMember(id=self.id, name=self.name, members=[Agent(id="impostor", name="Impostor")])

        with pytest.raises(Exception) as excinfo:
            StudioRunnerTools._fresh_copy(SwapsMember(id="t", name="T", members=[Agent(id="real", name="Real")]))
        assert "real" in str(excinfo.value)

    def test_dropped_member_is_refused(self):
        from agno.agent import Agent
        from agno.team import Team

        class DropsMember(Team):
            def deep_copy(self, **kwargs):
                return DropsMember(id=self.id, name=self.name, members=[Agent(id="a", name="A")])

        original = DropsMember(id="t", name="T", members=[Agent(id="a", name="A"), Agent(id="b", name="B")])
        with pytest.raises(Exception) as excinfo:
            StudioRunnerTools._fresh_copy(original)
        assert "member count changed" in str(excinfo.value)

    def test_swap_nested_below_the_first_level_is_refused(self):
        from agno.agent import Agent
        from agno.team import Team

        class SwapsGrandchild(Team):
            def deep_copy(self, **kwargs):
                inner = Team(id="inner", name="Inner", members=[Agent(id="impostor", name="Impostor")])
                return SwapsGrandchild(id=self.id, name=self.name, members=[inner])

        original = SwapsGrandchild(
            id="outer", name="Outer", members=[Team(id="inner", name="Inner", members=[Agent(id="real", name="Real")])]
        )
        with pytest.raises(Exception) as excinfo:
            StudioRunnerTools._fresh_copy(original)
        assert "real" in str(excinfo.value)

    def test_workflow_step_whose_executor_holds_a_shared_member_is_refused(self, db):
        """A step whose team is a fresh copy still leaks if one of that team's own
        members is the registry singleton, so the check descends into the executor."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.team import Team

        shared_member = Agent(id="shared", name="Shared")
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db], agents=[shared_member]), db=db)

        step = type("S", (), {"name": "s", "agent": None, "team": Team(id="t", name="T", members=[shared_member])})()
        with pytest.raises(Exception) as excinfo:
            runner._require_isolated_steps(type("W", (), {"steps": [step]})(), "wf")
        assert "shared" in str(excinfo.value)

    def test_step_member_without_deep_copy_is_shared_by_design(self, db):
        """The step check descends into an executor's members, so it has to honour the
        same rule _shared_member does: a member with no deep_copy holds no per-run
        state to isolate, and refusing it would make a remote member undispatchable."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.team import Team

        class _RemoteLike(Agent):
            deep_copy = None  # a remote proxy: nothing to isolate

        remote = _RemoteLike(id="remote", name="Remote")
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db], agents=[remote]), db=db)
        step = type("S", (), {"name": "s", "agent": None, "team": Team(id="t", name="T", members=[remote])})()
        runner._require_isolated_steps(type("W", (), {"steps": [step]})(), "wf")

    def test_step_executor_itself_is_refused_without_that_exemption(self, db):
        from agno.agent import Agent
        from agno.registry import Registry

        class _RemoteLike(Agent):
            deep_copy = None

        remote = _RemoteLike(id="remote", name="Remote")
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db], agents=[remote]), db=db)
        step = type("S", (), {"name": "s", "agent": remote, "team": None})()
        with pytest.raises(Exception):
            runner._require_isolated_steps(type("W", (), {"steps": [step]})(), "wf")

    def test_code_defined_workflow_step_executor_that_copies_to_itself_is_refused(self, db):
        """A workflow holds steps, not members, so the member checks say nothing
        about a step executor. An executor whose deep_copy returns the original
        dispatches the shared instance, and per-run mutation of it crosses
        callers."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        class _SelfCopy(Agent):
            def deep_copy(self, *, update=None):
                return self

        shared = _SelfCopy(id="leaky", name="Leaky", model=OpenAIResponses(id="gpt-5.4"))
        wf = Workflow(id="flow", name="Flow", db=db, steps=[Step(name="s", agent=shared)])
        # Not in the registry: the copy is judged against the original, so the
        # refusal does not depend on knowing the registry's instances.
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db]), db=db, include_workflows=[wf])

        result = _loads(runner.run_workflow("flow", "hello"))
        assert "agent is still shared" in result["error"]

    def test_step_executor_whose_member_survives_the_copy_is_refused(self, db):
        """A step executor that copies cleanly still leaks when one of its own
        members did not, so the check descends into the copied executor."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.team import Team
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        class _SelfCopy(Agent):
            def deep_copy(self, *, update=None):
                return self

        member = _SelfCopy(id="nested-leaky", name="Nested", model=OpenAIResponses(id="gpt-5.4"))
        crew = Team(id="crew", name="Crew", model=OpenAIResponses(id="gpt-5.4"), members=[member])
        wf = Workflow(id="flow", name="Flow", db=db, steps=[Step(name="s", team=crew)])
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db]), db=db, include_workflows=[wf])

        result = _loads(runner.run_workflow("flow", "hello"))
        assert "still shares member 'nested-leaky'" in result["error"]

    def test_db_team_holding_a_registry_singleton_member_is_refused(self, db, registry):
        """Team.from_dict resolves a member the database does not hold through
        the registry and keeps whatever deep_copy returned, so a class that
        returns itself puts the singleton into the rebuilt team. The workflow
        path already refuses this graph; the team path has to agree."""
        from agno.agent import Agent

        class _SelfCopy(Agent):
            def deep_copy(self, *, update=None):
                return self

        worker = _SelfCopy(id="worker", name="Worker", model=OpenAIResponses(id="gpt-5.4"))
        registry.agents = [worker]
        db.upsert_component(component_id="crew", component_type="team", name="Crew")
        db.upsert_config(
            component_id="crew",
            stage="published",
            config={
                "id": "crew",
                "name": "Crew",
                "model": {"id": "gpt-5.4", "provider": "OpenAI"},
                "members": [{"type": "agent", "agent_id": "worker"}],
            },
        )
        runner = StudioRunnerTools(registry=registry, db=db)

        result = _loads(runner.run_team("crew", "hello"))
        assert "deep_copy returned the shared registry instance" in result["error"]

    def test_callable_factory_members_and_tools_do_not_crash_the_graph_walk(self):
        """members= and tools= accept callable factories, so the nested-tools walk
        must skip what it cannot iterate instead of crashing dispatch."""
        from agno.agent import Agent
        from agno.team import Team

        with_tool_factory = Team(id="t", name="T", members=[Agent(id="m", name="M", tools=lambda: [])])
        assert StudioRunnerTools._unresolved_below(with_tool_factory) is None

        lazy_members = Team(id="t2", name="T2", members=lambda: [Agent(id="m2", name="M2")])
        with_member_factory = Team(id="outer", name="Outer", members=[lazy_members])
        assert StudioRunnerTools._unresolved_below(with_member_factory) is None

    def test_step_executor_with_callable_factory_members_passes_the_isolation_check(self, db):
        """The isolation walk descends through member lists; a member team whose
        members= is a callable factory must be skipped, not iterated."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.team import Team

        registered = Agent(id="registered", name="Registered")
        runner = StudioRunnerTools(registry=Registry(name="R", dbs=[db], agents=[registered]), db=db)
        lazy = Team(id="lazy", name="Lazy", members=lambda: [Agent(id="m", name="M")])
        step = type("S", (), {"name": "s", "agent": None, "team": Team(id="t", name="T", members=[lazy])})()
        runner._require_isolated_steps(type("W", (), {"steps": [step]})(), "wf")

    def test_copy_refusal_reaches_the_caller_as_its_own_message(self, db):
        """DispatchCopyError is a deliberate refusal with an actionable message, so it
        must not be wrapped as a resolve failure and logged with a traceback."""
        from agno.agent import Agent

        class _Broken(Agent):
            def deep_copy(self, **kwargs):
                return self

        runner = StudioRunnerTools(db=db, include_agents=[_Broken(id="b", name="B")])
        error = _loads(runner.run_agent("b", "x", _agno_run_context=_context()))["error"]
        assert error.startswith("deep_copy of 'b'")

    def test_an_ambiguous_registry_name_stays_ambiguous(self, db):
        """The undispatchable re-lookup must not swallow ambiguity into "not found"."""
        from agno.agent import Agent
        from agno.registry import Registry

        registry = Registry(name="R", dbs=[db], agents=[Agent(id="a1", name="Dup"), Agent(id="a2", name="Dup")])
        runner = StudioRunnerTools(registry=registry, db=db)
        error = _loads(runner.run_agent("Dup", "x", _agno_run_context=_context()))["error"]
        assert "Ambiguous" in error and "a1" in error and "a2" in error

    def test_a_null_member_id_still_loads_for_reads_and_edits(self, db):
        """The refusal is what stops the run; it must not also stop the component
        loading, or the bad reference can never be seen and repaired. Same split
        _require_faithful_rebuild uses."""
        config = {"id": "squad", "name": "Squad", "members": [{"agent_id": None, "name": "Ghost"}]}
        runner = StudioRunnerTools(db=db)

        # Dispatch refuses.
        with pytest.raises(Exception) as excinfo:
            runner._require_resolvable_member_ids("team", "squad", config)
        assert "no id" in str(excinfo.value)

        # The read path does not call it at all.
        import inspect

        source = inspect.getsource(StudioRunnerTools._load_team_from_db)
        before_call = source.split("_require_resolvable_member_ids")[0]
        assert "if for_dispatch:" in before_call


def test_dispatch_resolves_members_at_pinned_versions(tmp_path):
    """A dispatched team must execute the member versions pinned at team-save
    time, matching what get_team_by_id and Team.load resolve."""
    from agno.agent.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.registry import Registry
    from agno.team.team import Team
    from agno.tools.studio_runner import StudioRunnerTools

    db = SqliteDb(db_file=str(tmp_path / "runner_pin.db"))
    member = Agent(id="rp-member", name="Member", description="v1 desc")
    Team(id="rp-team", name="Team", members=[member]).save(db=db)
    member.description = "v3 desc"
    member.save(db=db)

    runner = StudioRunnerTools(registry=Registry(), db=db)
    team = runner._load_team_from_db("rp-team", for_dispatch=True)

    assert team is not None
    assert team.members[0].description == "v1 desc"


def test_dispatch_judges_pinned_members_against_their_pinned_config(tmp_path):
    """A republish of a pinned member must not make the pinned parent
    undispatchable: fidelity guards compare the rebuilt member against the
    config version it was built from, not the member's current version."""
    from agno.agent.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.models.openai import OpenAIChat
    from agno.registry import Registry
    from agno.team.team import Team
    from agno.tools.studio_runner import StudioRunnerTools

    def weather(city: str) -> str:
        """Weather."""
        return city

    db = SqliteDb(db_file=str(tmp_path / "pin_fidelity.db"))
    member = Agent(id="fm", name="Member")
    Team(id="ft", name="Team", members=[member]).save(db=db)
    member.model = OpenAIChat(id="gpt-4o-mini")
    member.tools = [weather]
    member.save(db=db)

    runner = StudioRunnerTools(registry=Registry(), db=db)
    team = runner._load_team_from_db("ft", for_dispatch=True)

    assert team is not None
    assert team.members[0].id == "fm"


def test_dispatch_never_mixes_config_and_links_from_different_versions(tmp_path):
    """A publish between the config read and any later read must not produce a
    hybrid artifact: links and guards use the version the config row resolved."""
    from agno.agent.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.registry import Registry
    from agno.team.team import Team
    from agno.tools.studio_runner import StudioRunnerTools

    db = SqliteDb(db_file=str(tmp_path / "race.db"))
    member = Agent(id="rv-m", name="M", description="v1")
    Team(id="rv-t", name="T", members=[member]).save(db=db)

    runner = StudioRunnerTools(registry=Registry(), db=db)
    real_get_config = db.get_config
    state = {"raced": False}

    def racy_get_config(component_id=None, version=None, **kwargs):
        row = real_get_config(component_id=component_id, version=version, **kwargs)
        if not state["raced"] and component_id == "rv-t":
            state["raced"] = True
            member.description = "v2"
            member.save(db=db)
            Team(id="rv-t", name="T", members=[member]).save(db=db)
        return row

    db.get_config = racy_get_config
    try:
        team_obj = runner._load_team_from_db("rv-t", for_dispatch=True)
    finally:
        del db.get_config

    assert team_obj is not None
    assert team_obj.members[0].description == "v1"


def test_dispatch_team_member_pins_pair_each_occurrence_with_its_own_config(tmp_path):
    """Two slots in a team pin the same member id at different versions.

    StudioRunnerTools must compare each rebuilt member instance against the
    config version pinned for its own position:
    - when both pinned versions are satisfiable, dispatch succeeds without
      falsely comparing v1 against v2's config;
    - when v2 (pos 1) has an unresolvable reference while v1 (pos 0) does not,
      dispatch refuses instead of collapsing by id onto pos 0.
    """
    from agno.agent.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.models.openai import OpenAIResponses
    from agno.registry import Registry
    from agno.team.team import Team
    from agno.tools.studio_runner import StudioRunnerTools

    def tool_v1(x: str) -> str:
        """Tool v1."""
        return x

    def tool_v2(x: str) -> str:
        """Tool v2."""
        return x

    db = SqliteDb(db_file=str(tmp_path / "team_dup_fidelity.db"))
    model = OpenAIResponses(id="gpt-5.4")
    member_v1 = Agent(id="dup-m", name="Member V1", model=model, tools=[tool_v1])
    member_v2 = Agent(id="dup-m", name="Member V2", model=model, tools=[tool_v2])
    Team(id="dup-ft", name="Dup Fidelity Team", model=model, members=[member_v1, member_v2]).save(db=db)

    full_runner = StudioRunnerTools(registry=Registry(models=[model], tools=[tool_v1, tool_v2]), db=db)
    loaded = full_runner._load_team_from_db("dup-ft", for_dispatch=True)
    assert loaded is not None
    assert [m.tools[0].name for m in loaded.members] == ["tool_v1", "tool_v2"]

    partial_runner = StudioRunnerTools(registry=Registry(models=[model], tools=[tool_v1]), db=db)
    error = _loads(partial_runner.run_team("dup-ft", "hi")).get("error", "")
    assert "tool_v2" in error
    assert "dup-m" in error

    # Even when Team.from_dict succeeds (parser_model reconstructs without failing
    # strict load), StudioRunnerTools._check_references must compare pos 0 (v1)
    # against v1's config rather than collapsing onto v2's config.
    rich_v1 = Agent(id="dup-pm", name="Rich V1", model=model, parser_model=OpenAIResponses(id="gpt-5.5"))
    plain_v2 = Agent(id="dup-pm", name="Plain V2", model=model)
    Team(id="dup-pm-team", name="Dup PM Team", model=model, members=[rich_v1, plain_v2]).save(db=db)

    pm_runner = StudioRunnerTools(registry=Registry(models=[model]), db=db)
    pm_error = _loads(pm_runner.run_team("dup-pm-team", "hi")).get("error", "")
    assert "parser_model" in pm_error
    assert "dup-pm" in pm_error


class TestNestedWorkflowIsolation:
    """The isolation check must descend into a nested workflow's own steps.

    Step.from_dict keeps the shared registry agent when its deep_copy raises
    or returns itself. The nested workflow above it copies fine, so nothing
    looks wrong at that level -- the singleton is one level further down,
    exactly where the walk used to stop.
    """

    def _registry_with_sticky_nested(self):
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        class StickyAgent(Agent):
            def deep_copy(self, **kwargs):
                return self

        sticky = StickyAgent(id="a_shared", name="A")
        nested = Workflow(id="nested_wf", name="N", steps=[Step(name="inner", agent=sticky)])
        registry = Registry(name="R")
        registry.agents.append(sticky)
        registry.workflows.append(nested)
        return registry, sticky, nested

    def test_a_singleton_inside_a_nested_workflow_is_refused(self):
        from agno.tools.studio_runner import DispatchCopyError, StudioRunnerTools
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        registry, sticky, nested = self._registry_with_sticky_nested()
        parent = Workflow(id="p1", name="P", steps=[Step(name="callnested", workflow=nested)])
        rebuilt = Workflow.from_dict(parent.to_dict(), registry=registry, strict=True)

        # The rebuild really does hand back the singleton one level down.
        assert rebuilt.steps[0].workflow.steps[0].agent is sticky

        runner = StudioRunnerTools(registry=registry, include_all_components=True)
        with pytest.raises(DispatchCopyError, match="a_shared"):
            runner._require_isolated_steps(rebuilt, "p1")

    def test_an_isolated_nested_workflow_still_dispatches(self):
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.tools.studio_runner import StudioRunnerTools
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        clean = Agent(id="clean", name="C")
        nested = Workflow(id="clean_wf", name="CN", steps=[Step(name="i", agent=clean)])
        registry = Registry(name="R2")
        registry.agents.append(clean)
        registry.workflows.append(nested)
        parent = Workflow(id="p2", name="P2", steps=[Step(name="c", workflow=nested)])
        rebuilt = Workflow.from_dict(parent.to_dict(), registry=registry, strict=True)

        StudioRunnerTools(registry=registry, include_all_components=True)._require_isolated_steps(rebuilt, "p2")

    def test_a_self_referencing_nested_workflow_terminates(self):
        from agno.tools.studio_runner import StudioRunnerTools
        from agno.workflow.step import Step

        registry, _sticky, _nested = self._registry_with_sticky_nested()
        step = Step(name="loop", executor=lambda step_input: None)
        step.workflow = type("W", (), {"steps": [step]})()  # type: ignore[assignment]
        runner = StudioRunnerTools(registry=registry, include_all_components=True)

        runner._require_isolated_steps(type("W", (), {"steps": [step]})(), "wf")

    def _nested_with_bare_agent_step(self, agent):
        """A nested registry workflow whose step IS the agent, with no Step
        wrapper around it."""
        from agno.registry import Registry
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        nested = Workflow(id="nested_wf", name="N", steps=[agent])
        registry = Registry(name="R")
        registry.agents.append(agent)
        registry.workflows.append(nested)
        parent = Workflow(id="p3", name="P3", steps=[Step(name="call", workflow=nested)])
        return registry, parent, nested

    def test_a_bare_agent_step_inside_a_nested_workflow_is_refused(self):
        """A step list accepts a bare component, and then the node IS the
        executor. Reading only .agent/.team/.workflow finds nothing to judge and
        the singleton reaches dispatch."""
        from agno.agent import Agent
        from agno.tools.studio_runner import DispatchCopyError, StudioRunnerTools

        class StickyAgent(Agent):
            def deep_copy(self, **kwargs):
                return self

        sticky = StickyAgent(id="a_shared", name="A")
        registry, parent, nested = self._nested_with_bare_agent_step(sticky)
        rebuilt = nested.deep_copy()
        parent.steps[0].workflow = rebuilt

        # The copy of the nested workflow really does hand back the singleton.
        assert rebuilt.steps[0] is sticky

        runner = StudioRunnerTools(registry=registry, include_all_components=True)
        with pytest.raises(DispatchCopyError, match="a_shared"):
            runner._require_isolated_steps(parent, "p3")

    def test_a_copyable_bare_agent_step_in_the_same_shape_still_dispatches(self):
        """The identical shape with an agent that copies normally must not be
        refused: a false refusal here breaks dispatch for working workflows."""
        from agno.agent import Agent
        from agno.tools.studio_runner import StudioRunnerTools

        clean = Agent(id="a_clean", name="A")
        registry, parent, nested = self._nested_with_bare_agent_step(clean)
        rebuilt = nested.deep_copy()
        parent.steps[0].workflow = rebuilt

        assert rebuilt.steps[0] is not clean

        StudioRunnerTools(registry=registry, include_all_components=True)._require_isolated_steps(parent, "p3")

    def test_a_bare_step_with_no_deep_copy_is_judged_without_the_proxy_exemption(self):
        """A bare component step is judged at depth 0, where "no deep_copy means
        shared by design" does not apply. That exemption exists for members a
        rebuilt parent holds -- a remote proxy carries no per-run state. The step
        itself is not a member: nothing above it was rebuilt, so the singleton
        reaches dispatch exactly as the registry holds it."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.tools.studio_runner import DispatchCopyError, StudioRunnerTools
        from agno.workflow.workflow import Workflow

        class ProxyAgent(Agent):
            deep_copy = None  # type: ignore[assignment]

        proxy = ProxyAgent(id="a_proxy", name="A")
        registry = Registry(name="R")
        registry.agents.append(proxy)
        wf = Workflow(id="p4", name="P4", steps=[proxy])

        runner = StudioRunnerTools(registry=registry, include_all_components=True)
        with pytest.raises(DispatchCopyError, match="a_proxy"):
            runner._require_isolated_steps(wf, "p4")

    def test_an_unnamed_shared_step_reads_as_unknown_not_as_none(self):
        """Neither id nor name is required, and "instance of 'None'" reads like
        the check found a null rather than a component it cannot name. The
        sibling member guard spells the same gap '?'."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.tools.studio_runner import DispatchCopyError, StudioRunnerTools
        from agno.workflow.workflow import Workflow

        class AnonymousAgent(Agent):
            deep_copy = None  # type: ignore[assignment]

        anonymous = AnonymousAgent(id=None, name=None)
        registry = Registry(name="R")
        registry.agents.append(anonymous)
        wf = Workflow(id="p5", name="P5", steps=[anonymous])

        runner = StudioRunnerTools(registry=registry, include_all_components=True)
        with pytest.raises(DispatchCopyError, match=r"instance of '\?'"):
            runner._require_isolated_steps(wf, "p5")

    def test_a_leak_below_a_bare_step_names_the_leak_as_a_member_of_it(self):
        """When the leak sits below the step rather than being the step, the
        message has to say so. "instance of 'a_shared' below it" reads as if the
        step itself were the singleton and something else were below it; the
        step is fine and one of its members is not."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.team import Team
        from agno.tools.studio_runner import DispatchCopyError, StudioRunnerTools
        from agno.workflow.workflow import Workflow

        class StickyAgent(Agent):
            def deep_copy(self, **kwargs):
                return self

        sticky = StickyAgent(id="a_shared", name="A")
        registry = Registry(name="R")
        registry.agents.append(sticky)
        wf = Workflow(id="p6", name="P6", steps=[Team(id="t6", name="T6", members=[sticky])])

        runner = StudioRunnerTools(registry=registry, include_all_components=True)
        with pytest.raises(DispatchCopyError) as excinfo:
            runner._require_isolated_steps(wf, "p6")

        assert "instance of a member below it, 'a_shared'" in str(excinfo.value)

    def test_an_unnamed_leaked_member_of_a_step_executor_reads_as_unknown(self):
        """The executor branch spells the leaked member the same way the step
        branch does: a component with neither id nor name is '?', not 'None'."""
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.team import Team
        from agno.tools.studio_runner import DispatchCopyError, StudioRunnerTools
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        class AnonymousStickyAgent(Agent):
            def deep_copy(self, **kwargs):
                return self

        anonymous = AnonymousStickyAgent(id=None, name=None)
        registry = Registry(name="R")
        registry.agents.append(anonymous)
        team = Team(id="t7", name="T7", members=[anonymous])
        wf = Workflow(id="p7", name="P7", steps=[Step(name="s", team=team)])

        runner = StudioRunnerTools(registry=registry, include_all_components=True)
        with pytest.raises(DispatchCopyError) as excinfo:
            runner._require_isolated_steps(wf, "p7")

        message = str(excinfo.value)
        assert "a member of team 't7', '?'" in message
        assert "'None'" not in message


class TestNestedWorkflowIsolationSpellings:
    """A steps= value may be a list or a single container, and the check has to
    reach the leak either way -- reading only the list spelling walks past a
    whole subtree, which is the leak this refusal exists for."""

    def _leaks(self, nested_steps, workflow_agent=None):
        from agno.agent import Agent
        from agno.registry import Registry
        from agno.tools.studio_runner import DispatchCopyError, StudioRunnerTools
        from agno.workflow.step import Step
        from agno.workflow.workflow import Workflow

        class StickyAgent(Agent):
            def deep_copy(self, **kwargs):
                return self

        sticky = StickyAgent(id="a_shared", name="A")
        nested = Workflow(id="nested_wf", name="N", steps=nested_steps(Step(name="inner", agent=sticky)))
        registry = Registry(name="R")
        registry.agents.append(sticky)
        registry.workflows.append(nested)
        if workflow_agent is not None:
            nested.agent = workflow_agent
            registry.agents.append(workflow_agent)
        parent = Workflow(id="p", name="P", steps=[Step(name="call", workflow=nested)])
        rebuilt = Workflow.from_dict(parent.to_dict(), registry=registry, strict=True)
        runner = StudioRunnerTools(registry=registry, include_all_components=True)
        try:
            runner._require_isolated_steps(rebuilt, "p")
            return False
        except DispatchCopyError:
            return True

    def test_a_steps_container_as_the_steps_value_is_reached(self):
        from agno.workflow.steps import Steps

        assert self._leaks(lambda step: Steps(name="grp", steps=[step]))

    def test_a_loop_container_as_the_steps_value_is_reached(self):
        from agno.workflow.loop import Loop

        assert self._leaks(lambda step: Loop(name="lp", steps=[step], max_iterations=1))

    def test_a_container_inside_the_list_is_still_reached(self):
        from agno.workflow.steps import Steps

        assert self._leaks(lambda step: [Steps(name="grp", steps=[step])])

    def test_the_nested_workflows_own_agent_is_checked(self):
        from agno.agent import Agent
        from agno.workflow.step import Step

        class StickyAgent(Agent):
            def deep_copy(self, **kwargs):
                return self

        assert self._leaks(
            lambda step: [Step(name="x", executor=lambda step_input: None)],
            workflow_agent=StickyAgent(id="wf_agent", name="WA"),
        )


# ----------------------------------------------------------------------
# End to end: a real team dispatching itself through the real tool loop
# ----------------------------------------------------------------------


def _build_self_dispatch_model():
    from typing import AsyncIterator, Iterator

    from agno.models.base import Model
    from agno.models.message import MessageMetrics
    from agno.models.response import ModelResponse

    class SelfDispatchModel(Model):
        """Drives the observed pathology: every fresh run immediately asks to
        dispatch team 'looper' again, and only a tool RESULT makes it answer.

        The final answer names what the tool result was, so the test can read
        each nesting level's outcome off the shared recorder. The provider-call
        ceiling turns an unbounded recursion (the unguarded behavior) into a
        loud failure instead of a hang."""

        def __init__(self, recorder=None):
            super().__init__(id="self-dispatch-test", name="self-dispatch-test", provider="test")
            self.recorder = recorder if recorder is not None else {"provider_calls": 0, "finals": []}

        def __deepcopy__(self, memo):
            # Dispatch runs on a deep copy of the team; the recorder must stay
            # shared or the nested levels become invisible to the test.
            return type(self)(recorder=self.recorder)

        def _respond(self, messages) -> ModelResponse:
            self.recorder["provider_calls"] += 1
            if self.recorder["provider_calls"] > 12:
                raise AssertionError("runaway self-dispatch: the guard did not stop the loop")
            tool_results = [
                str(getattr(m, "content", "")) for m in (messages or []) if getattr(m, "role", None) == "tool"
            ]
            if tool_results:
                verdict = "saw-refusal" if "Refusing to dispatch" in tool_results[-1] else "saw-success"
                self.recorder["finals"].append(verdict)
                return ModelResponse(content=verdict, role="assistant", response_usage=MessageMetrics())
            return ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "dispatch-1",
                        "type": "function",
                        "function": {
                            "name": "run_team",
                            "arguments": json.dumps({"team_id": "looper", "message": "keep going"}),
                        },
                    }
                ],
                response_usage=MessageMetrics(),
            )

        def invoke(self, messages=None, *args, **kwargs) -> ModelResponse:
            return self._respond(messages)

        async def ainvoke(self, messages=None, *args, **kwargs) -> ModelResponse:
            return self._respond(messages)

        def invoke_stream(self, messages=None, *args, **kwargs) -> Iterator[ModelResponse]:
            yield self._respond(messages)

        async def ainvoke_stream(self, messages=None, *args, **kwargs) -> AsyncIterator[ModelResponse]:
            yield self._respond(messages)

        def parse_args(self, *args, **kwargs):
            return {}

        def _parse_provider_response(self, response, **kwargs) -> ModelResponse:
            return response

        def _parse_provider_response_delta(self, response) -> ModelResponse:
            return response

    return SelfDispatchModel()


class TestEndToEndSelfDispatch:
    def test_the_observed_loop_never_starts(self, db, tmp_path):
        # The 3.0.0a4 pathology in miniature: a team whose runner toolkit can
        # reach the team itself, driven by a model that re-dispatches whenever
        # it has no tool result yet. Unguarded, every nesting level starts
        # another; the recorder's ceiling fails the test loudly if that comes
        # back. Guarded, the framework injects the calling team into the tool
        # call, so the very FIRST self-dispatch is refused and no nested run
        # ever exists -- this is the reported top-level repro, end to end
        # through the real injection machinery.
        from agno.agent.agent import Agent
        from agno.team.team import Team

        model = _build_self_dispatch_model()
        member = Agent(id="bystander", name="Bystander", model=model.__deepcopy__({}))
        dispatchable: List[Any] = []
        toolkit = StudioRunnerTools(db=db, include_teams=dispatchable)
        team = Team(
            id="looper",
            name="Looper",
            model=model,
            members=[member],
            tools=[toolkit],
            db=db,
        )
        dispatchable.append(team)

        output = team.run("go", session_id="probe-sess", user_id="probe", stream=False)

        # One run reached a model, twice: the dispatch attempt, then the final
        # answer over the refusal. No nested run ever produced a final.
        assert model.recorder["finals"] == ["saw-refusal"]
        assert output.content == "saw-refusal"
        assert model.recorder["provider_calls"] == 2


# ----------------------------------------------------------------------
# Cancel cascade: dispatched sub-runs register under the caller's run
# ----------------------------------------------------------------------


class TestDispatchCancelCascade:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_sub_run_registers_under_the_caller_run(self, db, kind, use_async):
        # A team or workflow caller's cancel_run cascades through
        # get_member_run_ids; without registration an escaped dispatch is
        # unstoppable from the outside, which is how the observed runaway
        # outlived its HTTP client.
        from agno.run.cancel import get_member_run_ids

        stub, runner = _guarded_stub(kind, db)
        out = await _dispatch(runner, kind, use_async, context=_context())
        assert "error" not in out
        assert isinstance(stub.seen_run_id, str) and stub.seen_run_id
        assert stub.seen_run_id in get_member_run_ids("caller-run")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_sessionless_dispatch_still_gets_a_run_id(self, db, kind, use_async):
        from agno.run.cancel import get_member_run_ids

        stub, runner = _guarded_stub(kind, db)
        out = await _dispatch(runner, kind, use_async, context=None)
        assert "error" not in out
        assert isinstance(stub.seen_run_id, str) and stub.seen_run_id
        assert get_member_run_ids("caller-run") == set()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _DISPATCH_TOOLS)
    async def test_refused_dispatch_registers_nothing(self, db, kind, use_async):
        from agno.run.cancel import get_member_run_ids

        stub, runner = _guarded_stub(kind, db)
        out = await _dispatch(
            runner, kind, use_async, context=_dispatched_context([f"{kind}:{_STUB_CLASSES[kind].id}"])
        )
        assert "error" in out
        assert get_member_run_ids("caller-run") == set()


# ----------------------------------------------------------------------
# self_dispatch="once": one nested self-run, never a second
# ----------------------------------------------------------------------


class TestSelfDispatchOnce:
    def test_never_is_the_default(self, db):
        assert StudioRunnerTools(db=db).self_dispatch == "never"

    def test_invalid_value_rejected_at_construction(self, db):
        with pytest.raises(ValueError, match="self_dispatch"):
            StudioRunnerTools(db=db, self_dispatch="always")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _CALLER_TOOLS)
    async def test_once_allows_the_first_self_dispatch(self, db, kind, use_async):
        # The caller is exempt from the membership test exactly once: the
        # top-level run inherited nothing, so its own token does not block it.
        stub, runner = _guarded_stub(kind, db, self_dispatch="once")
        out = await _dispatch(runner, kind, use_async, context=_context(), **_caller_kwargs(kind, stub))
        assert "error" not in out
        assert stub.seen is not None
        assert stub.seen_metadata == {_CHAIN_KEY: [f"{kind}:{stub.id}"], _DEPTH_KEY: 1}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind,use_async", _CALLER_TOOLS)
    async def test_once_refuses_the_second_self_dispatch(self, db, kind, use_async):
        # The first self-run inherits its caller in the lineage, so the same
        # dispatch from INSIDE it is a cycle, not another "once".
        stub, runner = _guarded_stub(kind, db, self_dispatch="once")
        out = await _dispatch(runner, kind, use_async, context=_context(), **_caller_kwargs(kind, stub))
        assert "error" not in out

        nested = _context()
        nested.metadata = dict(stub.seen_metadata)
        stub.seen = None
        out = await _dispatch(runner, kind, use_async, context=nested, **_caller_kwargs(kind, stub))
        assert "already running" in out["error"]
        assert stub.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
    async def test_once_keeps_ping_pong_closed(self, db, use_async):
        # "once" exempts only the CALLER's own token; a component already in
        # the inherited lineage stays refused, so A -> B -> A is a cycle in
        # both modes.
        a = _StubTeam()
        a.id, a.name = "a", "A"
        b = _StubTeam()
        b.id, b.name = "b", "B"
        runner = StudioRunnerTools(db=db, include_teams=[a, b], max_dispatch_depth=3, self_dispatch="once")

        out = await _dispatch(runner, "team", use_async, identifier="b", context=_context(), caller_team=a)
        assert "error" not in out

        nested = _context()
        nested.metadata = dict(b.seen_metadata)
        out = await _dispatch(runner, "team", use_async, identifier="a", context=nested, caller_team=b)
        assert "already running" in out["error"]
        assert a.seen is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
    async def test_once_covers_a_member_agents_parent_team(self, db, use_async):
        # Both caller tokens are exempt: a member agent's toolkit may start
        # one nested run of its own parent team.
        team, runner = _guarded_stub("team", db, self_dispatch="once")
        agent = _StubAgent()
        out = await _dispatch(runner, "team", use_async, context=_context(), caller_agent=agent, caller_team=team)
        assert "error" not in out
        # The member's own token rides the outgoing lineage too, so the nested
        # team cannot dispatch the member back either.
        assert team.seen_metadata[_CHAIN_KEY] == ["team:stub-team", "agent:stub"]

    def test_studio_tools_forwards_self_dispatch(self, registry, db):
        assert StudioTools(registry=registry, db=db)._runner_tools.self_dispatch == "never"
        assert StudioTools(registry=registry, db=db, self_dispatch="once")._runner_tools.self_dispatch == "once"


class TestEndToEndSelfDispatchOnce:
    def test_once_terminates_at_exactly_one_nested_level(self, db, tmp_path):
        # Same driver as TestEndToEndSelfDispatch, with the opt-in: the
        # top-level self-dispatch now executes, the nested run's re-dispatch
        # is refused as a cycle, and the tree ends there -- one consult, no
        # loop. The recorder's ceiling still fails loudly if unbounded
        # recursion ever comes back.
        from agno.agent.agent import Agent
        from agno.team.team import Team

        model = _build_self_dispatch_model()
        member = Agent(id="bystander", name="Bystander", model=model.__deepcopy__({}))
        dispatchable: List[Any] = []
        toolkit = StudioRunnerTools(db=db, include_teams=dispatchable, self_dispatch="once")
        team = Team(
            id="looper",
            name="Looper",
            model=model,
            members=[member],
            tools=[toolkit],
            db=db,
        )
        dispatchable.append(team)

        output = team.run("go", session_id="probe-sess", user_id="probe", stream=False)

        # The nested level finished first, and it finished REFUSED; the top
        # level completed normally on the nested result. Four provider calls:
        # two runs, two calls each.
        assert model.recorder["finals"] == ["saw-refusal", "saw-success"]
        assert output.content == "saw-success"
        assert model.recorder["provider_calls"] == 4


def test_legacy_postgres_rotation_keeps_routing_checks(db):
    from agno.agent import Agent
    from agno.db.postgres import PostgresDb
    from agno.tools.studio_runner import ComponentNotDispatchableError

    runtime = PostgresDb(id="prod", db_url="postgresql://u:new@localhost/db", db_schema="tenant")
    config = {"db": {**runtime.to_dict(), "db_url": "postgresql://u:old@localhost/db"}}
    runner = StudioRunnerTools(db=db)
    agent = Agent(id="legacy", db=runtime)
    runner._require_matching_db(config, agent, "agent", "legacy")
    config["db"]["session_table"] = "another_table"
    with pytest.raises(ComponentNotDispatchableError, match="session_table"):
        runner._require_matching_db(config, agent, "agent", "legacy")
