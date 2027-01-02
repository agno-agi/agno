"""Studio copies are new, private drafts that must reload before they can be saved."""

import json
import time
from unittest.mock import Mock

import jwt
import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.agent.agent import get_agent_by_id
from agno.db.sqlite import SqliteDb
from agno.exceptions import ComponentRehydrationError
from agno.knowledge import Knowledge
from agno.knowledge.page import SearchResult, SearchResultFormat
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, Authorization
from agno.registry import Registry
from agno.run import RunContext
from agno.run.agent import RunInput, RunOutput
from agno.session.agent import AgentSession
from agno.tools.studio import StudioTools


def lookup(query: str) -> str:
    return query


@pytest.fixture
def studio(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "studio.db"))
    model = OpenAIResponses(id="gpt-5.6-luna", api_key="private-model-key")
    source = Agent(
        id="original",
        name="Original",
        db=db,
        model=model,
        tools=[lookup],
        instructions="Use the guide",
        user_id="reader",
        session_id="private-session",
        session_state={"private": "reader text"},
        metadata={"token": "private-token", "code_revision": "abc123"},
        add_history_to_context=True,
        max_tool_calls_from_history=6,
        tool_call_limit=15,
    )
    return StudioTools(registry=Registry(agents=[source], dbs=[db], models=[model], tools=[lookup]), db=db)


def test_copy_and_edit_never_change_the_original(studio):
    source = studio.registry.agents[0]
    ctx = RunContext(run_id="r", session_id="s", user_id="alice")
    result = json.loads(studio.copy_agent("original", "experiment", "Experiment", _agno_run_context=ctx))
    assert result["ok"], result
    assert result["data"]["version"] == 1
    assert result["data"]["stage"] == "draft"
    assert studio.db.get_component("experiment")["user_id"] == "alice"
    assert studio.db.get_component("experiment", user_id="bob") is None
    assert studio.db.get_current_config("experiment") is None
    assert studio.db.get_component("original") is None
    saved = studio.db.get_latest_config("experiment")["config"]
    assert saved["metadata"]["studio"]["source_agent_id"] == source.id
    assert saved["metadata"]["studio"]["source_revision"] == "abc123"
    for secret in ("reader", "private-session", "private-token", "private-model-key"):
        assert secret not in json.dumps(saved)
    edit = json.loads(studio.edit_agent("experiment", instructions="New", expected_version=1, _agno_run_context=ctx))
    assert edit["ok"], edit
    for version, expected in [(1, "Use the guide"), (2, "New")]:
        copy = get_agent_by_id(
            studio.db, "experiment", version=version, registry=studio.registry, published_only=False, strict=True
        )
        assert copy.model is source.model
        assert copy.tools[0].entrypoint("question") == "question"
        assert copy.instructions == expected
        assert copy.max_tool_calls_from_history == 6
        assert copy.tool_call_limit == 15
        assert copy.session_id is None and copy.user_id is None and copy.session_state is None
    assert source.instructions == "Use the guide"
    assert source.session_state == {"private": "reader text"}
    assert source.tools == [lookup]


@pytest.mark.asyncio
async def test_page_context_survives_a_cold_reload(studio):
    kb = Knowledge(name="Guide")
    kb.page_store = object()
    kb.search_pages = Mock(return_value=SearchResult())
    source = studio.registry.agents[0]
    source.context = kb.context(
        include_previous_query=True,
        expand_pages=False,
        max_tokens=4000,
        search_result_format=SearchResultFormat(score_field="confidence"),
    )
    source.followups = True
    source.followup_model = OpenAIResponses(id="followup", store=False)
    studio.registry.add_model(source.followup_model)
    studio.registry.add_knowledge(kb)
    result = json.loads(await studio.acopy_agent("original", "experiment", "Experiment"))
    assert result["ok"], result
    other = Registry(models=studio.registry.models, dbs=[studio.db], tools=[lookup], knowledge=[kb])
    assert json.loads(studio.edit_agent("experiment", instructions="New"))["ok"]
    for version in (1, 2):
        copied = get_agent_by_id(
            studio.db, "experiment", version=version, registry=other, published_only=False, strict=True
        )
        assert copied.context == source.context
        assert copied.followup_model is source.followup_model
        session = AgentSession(session_id="new", runs=[RunOutput(input=RunInput(input_content="first"))])
        copied.context(run_input=RunInput(input_content="next"), session=session)
        assert kb.search_pages.call_args.kwargs["alternatives"] == ["first", "first next"]
    with pytest.raises(ComponentRehydrationError, match="page context"):
        Agent.from_dict(
            studio.db.get_latest_config("experiment")["config"],
            registry=Registry(models=studio.registry.models, dbs=[studio.db], tools=[lookup]),
            strict=True,
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("instructions", lambda: "dynamic"),
        ("context", lambda: "context"),
        ("pre_hooks", [lambda: None]),
        ("tools", lambda: [lookup]),
        ("post_hooks", [lambda: None]),
        ("knowledge_retriever", lambda: []),
    ],
)
def test_unsupported_behavior_never_creates_a_partial_copy(studio, field, value):
    setattr(studio.registry.agents[0], field, value)
    result = json.loads(studio.copy_agent("original", "experiment", "Experiment"))
    assert not result["ok"]
    assert field in result["error"]["message"]
    assert studio.db.get_component("experiment") is None


def test_copy_respects_palette_and_exact_ids(studio):
    assert "copy_agent" not in StudioTools(studio.registry, versions=False).functions
    assert "copy_agent" not in StudioTools(studio.registry, create_agents=False).async_functions
    blocked = StudioTools(studio.registry, denied_tools=["lookup"])
    assert json.loads(blocked.copy_agent("original", "new", "New"))["error"]["code"] == "tool_not_allowed"
    assert not json.loads(studio.copy_agent("Original", "new", "New"))["ok"]
    assert not json.loads(studio.copy_agent("original", "original", "New"))["ok"]
    assert not json.loads(studio.copy_agent("original", "superagent", "New"))["ok"]
    assert json.loads(studio.copy_agent("original", "new", "New"))["ok"]
    assert json.loads(studio.copy_agent("original", "new", "New"))["error"]["code"] == "component_conflict"
    assert studio.db.get_latest_config("new")["version"] == 1


def test_copy_route_checks_source_and_creator(studio):
    secret = "test-signing-key-at-least-32-bytes-long"
    os = AgentOS(
        id="studio",
        db=studio.db,
        agents=studio.registry.agents,
        registry=studio.registry,
        authorization=Authorization(audience="studio", verification_keys=[secret], algorithm="HS256"),
        user_isolation=True,
        goals=False,
    )
    client = TestClient(os.get_app())

    def request(scopes):
        token = jwt.encode(
            {"sub": "alice", "aud": "studio", "scopes": scopes, "exp": int(time.time()) + 600},
            secret,
            algorithm="HS256",
        )
        return client.post(
            "/components/original/copy",
            json={"new_agent_id": "clone", "name": "Clone"},
            headers={"Authorization": f"Bearer {token}"},
        )

    grants = ["components:write", "agents:original:read", "agents:original:run"]
    for grant in grants:
        assert request([scope for scope in grants if scope != grant]).status_code == 403
    assert studio.db.get_component("clone") is None
    response = request(grants)
    assert response.status_code == 201, response.text
    assert response.json()["data"]["stage"] == "draft"
    assert studio.db.get_component("clone")["user_id"] == "alice"
    assert request(grants).status_code == 409


def test_copy_without_tools_excludes_model_request_secrets_even_on_edit(studio, monkeypatch):
    agent = studio.registry.agents[0]
    agent.tools = None
    to_dict = agent.model.to_dict
    monkeypatch.setattr(agent.model, "to_dict", lambda: {**to_dict(), "extra_headers": {"token": "secret-value"}})
    assert json.loads(studio.copy_agent("original", "experiment", "Experiment"))["ok"]
    assert "secret-value" not in json.dumps(studio.db.get_latest_config("experiment")["config"])
    assert json.loads(studio.edit_agent("experiment", instructions="Another draft"))["ok"]
    assert "secret-value" not in json.dumps(studio.db.get_latest_config("experiment")["config"])


def test_runtime_dependencies_are_not_copied(studio):
    studio.registry.agents[0].dependencies = {"token": "secret-value"}
    result = json.loads(studio.copy_agent("original", "experiment", "Experiment"))
    assert not result["ok"]
    assert "dependencies" in result["error"]["message"]
    assert "secret-value" not in str(result)
    assert studio.db.get_component("experiment") is None
