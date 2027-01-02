"""Private management capabilities follow the local AgentOS inventory."""

import json
import sys
from unittest.mock import MagicMock

import pytest

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.db.sqlite import SqliteDb
from agno.knowledge import Knowledge
from agno.os import AgentOS, OSManager
from agno.os.manager.prompts import BUILDER_EVAL_INSTRUCTIONS, EVAL_INSTRUCTIONS, MANAGE_KNOWLEDGE
from agno.registry import Registry
from agno.run import RunContext
from agno.tools.eval import EvalTools
from agno.tools.knowledge import KnowledgeManagementTools
from agno.workflow import Workflow

MODEL = "openai:gpt-5.6-luna"


@pytest.fixture
def db(tmp_path):
    return SqliteDb(db_file=str(tmp_path / "local.db"))


def _assert_management(server, *, knowledge, evals):
    builder = server._manager.builder
    assert sum(isinstance(t, KnowledgeManagementTools) for t in server.manager.tools) == int(knowledge)
    assert sum(isinstance(t, EvalTools) for t in builder.tools) == int(evals)
    assert sum(w.id == "manage-knowledge" for w in server._workflows) == int(knowledge)
    assert not any(isinstance(t, (KnowledgeManagementTools, EvalTools)) for t in server.registry.tools)
    assert not any(w.id == "manage-knowledge" for w in server.registry.workflows)
    prompt = "\n".join(server.manager.instructions())
    assert (MANAGE_KNOWLEDGE in prompt) == knowledge
    assert (EVAL_INSTRUCTIONS in prompt) == evals
    assert (BUILDER_EVAL_INSTRUCTIONS in builder.instructions) == evals


@pytest.mark.parametrize(
    "manager, knowledge, evals",
    [
        (True, True, True),
        (OSManager(), True, True),
        (OSManager(manage_knowledge=False), False, True),
        (OSManager(manage_evals=False), True, False),
        (OSManager(manage_knowledge=False, manage_evals=False), False, False),
    ],
)
def test_default_and_independent_opt_outs(db, manager, knowledge, evals):
    assert OSManager().manage_knowledge is OSManager().manage_evals is True
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    server = AgentOS(
        db=db,
        registry=Registry(models=[MODEL]),
        agents=[Agent(id="docs", model=MODEL, knowledge=kb)],
        manager=manager,
        telemetry=False,
    )
    server.resync(server.get_app())
    _assert_management(server, knowledge=knowledge, evals=evals)
    if knowledge:
        tools = next(t for t in server.manager.tools if isinstance(t, KnowledgeManagementTools))
        assert tools.functions["remove_content"].requires_confirmation
        assert tools.async_functions["remove_content"].requires_confirmation


@pytest.mark.parametrize("options", [{}, {"manager": False}])
def test_no_manager_stays_off(db, options):
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    server = AgentOS(db=db, agents=[Agent(id="docs", model=MODEL, knowledge=kb)], telemetry=False, **options)
    server.resync(server.get_app())
    assert server.manager is None
    assert not server.workflows


def test_minimal_manager_without_optional_dependencies(db, monkeypatch):
    for name in ("agno.tools.mcp", "fastmcp", "psycopg", "lancedb", "pgvector", "bs4"):
        monkeypatch.setitem(sys.modules, name, None)
    server = AgentOS(db=db, registry=Registry(models=[MODEL]), manager=True, telemetry=False)
    server.resync(server.get_app())
    assert not server.knowledge_instances and not server._eval_suites
    assert not server.workflows and server._knowledge_workflow is None
    assert MANAGE_KNOWLEDGE not in "\n".join(server.manager.instructions())


def test_missing_website_reader_keeps_search_without_jobs(db, monkeypatch):
    monkeypatch.setitem(sys.modules, "bs4", None)
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    server = AgentOS(db=db, knowledge=[kb], manager=OSManager(model=MODEL, access_docs=False), telemetry=False)
    server.resync(server.get_app())
    tools = next(t for t in server.manager.tools if isinstance(t, KnowledgeManagementTools))
    assert "search_knowledge_content" in tools.functions
    assert tools.functions["remove_content"].requires_confirmation
    unavailable = {"discover_pages", "ingest_url", "ingest_pages", "refresh_content", "refresh_knowledge"}
    assert unavailable.isdisjoint(tools.functions)
    assert unavailable.isdisjoint(tools.async_functions)
    assert not server.workflows and not tools.instructions
    assert MANAGE_KNOWLEDGE not in "\n".join(server.manager.instructions())


def test_unsupported_saved_suite_storage():
    server = AgentOS(
        db=InMemoryDb(),
        agents=[Agent(id="docs", model=MODEL)],
        manager=OSManager(model=MODEL, access_docs=False),
        goals=False,
        telemetry=False,
    )
    server.get_app()
    _assert_management(server, knowledge=False, evals=False)


def test_live_components_and_opt_out_resync(db):
    from agno.os.routers.evals.schemas import EvalSuiteInput

    config = OSManager(model=MODEL, access_docs=False)
    server = AgentOS(db=db, manager=config, telemetry=False)
    app = server.get_app()
    versioned = "version" in EvalSuiteInput.model_fields
    _assert_management(server, knowledge=False, evals=versioned)

    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    server.registry.add_knowledge(kb)
    agent = Agent(id="docs", model=MODEL)
    server.agents.append(agent)
    server.resync(app)
    _assert_management(server, knowledge=True, evals=True)
    server.resync(app)
    _assert_management(server, knowledge=True, evals=True)
    config.manage_evals = False
    server.resync(app)
    _assert_management(server, knowledge=True, evals=False)
    config.manage_evals = True
    server.registry.knowledge.clear()
    server.resync(app)
    _assert_management(server, knowledge=False, evals=True)
    server.agents.remove(agent)
    server.resync(app)
    _assert_management(server, knowledge=False, evals=versioned)


def test_catalog_only_collection_needs_no_background_workflow(db):
    kb = Knowledge(db=db, name="Docs")
    server = AgentOS(db=db, knowledge=[kb], manager=OSManager(model=MODEL, access_docs=False), telemetry=False)
    tools = next(t for t in server.manager.tools if isinstance(t, KnowledgeManagementTools))
    assert set(tools.functions) == {"list_knowledge_bases", "get_knowledge_status", "list_content"}
    assert not server.workflows and server._knowledge_workflow is None
    assert MANAGE_KNOWLEDGE not in "\n".join(server.manager.instructions())


def test_custom_eval_function_preserved(db):
    def run_eval_suite():
        return "custom"

    config = OSManager(model=MODEL, tools=[run_eval_suite], access_docs=False)
    server = AgentOS(db=db, agents=[Agent(id="docs", model=MODEL)], manager=config, telemetry=False)
    server.resync(server.get_app())
    assert run_eval_suite in server.manager.tools
    _assert_management(server, knowledge=False, evals=False)


@pytest.mark.parametrize("registered", [True, False])
def test_existing_workflow_wins(db, registered):
    custom = Workflow(id="manage-knowledge", name="Application")
    registry = Registry(workflows=[custom] if registered else [])
    server = AgentOS(
        db=db,
        registry=registry,
        workflows=[] if registered else [custom],
        knowledge=[Knowledge(db=db, name="Docs", vector_db=MagicMock())],
        manager=OSManager(model=MODEL, access_docs=False),
        telemetry=False,
    )
    server.resync(server.get_app())
    assert server.registry.workflows == [custom]
    assert (server.workflows or []) == ([] if registered else [custom])
    assert server._knowledge_workflow is None
    assert not any(isinstance(t, KnowledgeManagementTools) for t in server.manager.tools)


@pytest.mark.asyncio
async def test_local_development_and_public_request_isolation(db):
    from agno.os._public_context import _public_request, _PublicRequest

    server = AgentOS(
        db=db,
        agents=[Agent(id="docs", model=MODEL)],
        authorization=False,
        knowledge=[Knowledge(db=db, name="Docs", vector_db=MagicMock())],
        manager=OSManager(model=MODEL, access_docs=False),
        telemetry=False,
    )
    server._manager_app = server.get_app()
    knowledge = next(t for t in server.manager.tools if isinstance(t, KnowledgeManagementTools))
    evals = next(t for t in server._manager.builder.tools if isinstance(t, EvalTools))
    ctx = RunContext(run_id="r", session_id="s")
    assert json.loads(await knowledge.alist_knowledge_bases(ctx))["knowledge_bases"]
    assert json.loads(await evals.aget_evals(_agno_run_context=ctx))["ok"]
    token = _public_request.set(_PublicRequest(limiter=None, deadline=0))
    try:
        with pytest.raises(PermissionError, match="Public"):
            await knowledge.alist_knowledge_bases(ctx)
        with pytest.raises(PermissionError, match="Public"):
            await evals.aget_evals(_agno_run_context=ctx)
    finally:
        _public_request.reset(token)


def test_explicit_knowledge_toolkit_controls_the_entire_capability(db):
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    custom = KnowledgeManagementTools(kb, ingest_text=True, include_tools=["ingest_text"])
    server = AgentOS(
        db=db, knowledge=[kb], manager=OSManager(model=MODEL, access_docs=False, tools=[custom]), telemetry=False
    )
    server.resync(server.get_app())
    assert [t for t in server.manager.tools if isinstance(t, KnowledgeManagementTools)] == [custom]
    assert not server.workflows


def test_resync_preserves_application_tools_and_instructions(db):
    server = AgentOS(
        db=db,
        agents=[Agent(id="docs", model=MODEL)],
        knowledge=[Knowledge(db=db, name="Docs")],
        manager=OSManager(model=MODEL, access_docs=False),
        telemetry=False,
    )
    app = server.get_app()
    builder = server._manager.builder
    custom = EvalTools(server, include_tools=["get_evals"])
    builder.tools.append(custom)
    builder.instructions.append("Check with the operator.")
    server.resync(app)
    assert [t for t in builder.tools if isinstance(t, EvalTools)] == [custom]
    assert BUILDER_EVAL_INSTRUCTIONS not in builder.instructions
    assert EVAL_INSTRUCTIONS not in server.manager.instructions()
    assert "Check with the operator." in builder.instructions

    builder.tools.remove(custom)
    server.manager.instructions = ["Application instructions"]
    server.resync(app)
    assert server.manager.instructions == ["Application instructions"]
    assert "Check with the operator." in builder.instructions
    assert builder.instructions.count(BUILDER_EVAL_INSTRUCTIONS) == 1


def test_existing_agent_keeps_its_registry_id(db):
    agent = Agent(id="manage-knowledge", model=MODEL)
    server = AgentOS(
        db=db,
        agents=[agent],
        knowledge=[Knowledge(db=db, name="Docs", vector_db=MagicMock())],
        manager=OSManager(model=MODEL, access_docs=False),
        telemetry=False,
    )
    server.resync(server.get_app())
    assert agent in server.registry.agents
    assert not server.registry.is_component_excluded(agent)
    assert not server.workflows


def test_partial_storage_does_not_advertise_evals(db, monkeypatch):
    monkeypatch.setattr(db, "get_eval_runs", None)
    server = AgentOS(
        db=db,
        agents=[Agent(id="docs", model=MODEL)],
        manager=OSManager(model=MODEL, access_docs=False),
        telemetry=False,
    )
    _assert_management(server, knowledge=False, evals=False)
