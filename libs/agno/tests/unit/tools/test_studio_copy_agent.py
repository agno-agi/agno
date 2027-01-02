"""Studio copies are new, private drafts that must reload before they can be saved."""

import json
import time
from contextlib import closing
from unittest.mock import AsyncMock, Mock

import jwt
import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent, FollowupConfig
from agno.agent._tools import parse_tools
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
from agno.tools import Toolkit, tool
from agno.tools._studio_copy import _same_model_settings
from agno.tools.calculator import CalculatorTools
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
    assert any("session_state" in warning for warning in result["warnings"])
    assert "reader text" not in str(result)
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
async def test_copy_after_client_initialization(studio, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-env-key")
    first = Agent(id="first", model=OpenAIResponses(id="gpt-5.6-luna"))
    second = Agent(id="second", model=OpenAIResponses(id="gpt-5.6-luna"))
    os = AgentOS(id="studio", db=studio.db, agents=[first, second], goals=False)
    client = TestClient(os.get_app())

    def copy(target):
        return client.post("/components/second/copy", json={"new_agent_id": target, "name": target})

    assert copy("fresh").status_code == 201
    async with second.model.get_async_client():
        assert copy("warm").status_code == 201
        assert first.model.api_key is None
        with first.model.get_client():
            assert copy("both").status_code == 201
    assert "test-env-key" not in json.dumps(studio.db.get_latest_config("warm"))


@pytest.mark.parametrize("provider", ["azure", "gemini", "openrouter", "bedrock"])
def test_copy_when_only_the_registry_model_has_run(studio, monkeypatch, provider):
    if provider == "azure":
        from agno.models.azure import AzureOpenAI as Model

        monkeypatch.setenv("AZURE_OPENAI_API_KEY", "test-env-key")
        monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com")
    elif provider == "gemini":
        pytest.importorskip("google.genai")
        from agno.models.google import Gemini as Model

        monkeypatch.setenv("GOOGLE_API_KEY", "test-env-key")
        monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")
    elif provider == "bedrock":
        pytest.importorskip("boto3")
        from agno.models.aws import AwsBedrock as Model

        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test-env-key")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-env-secret")
        monkeypatch.setenv("AWS_REGION", "us-east-1")
    else:
        from agno.models.openrouter import OpenRouter as Model

        monkeypatch.setenv("OPENROUTER_API_KEY", "test-env-key")
    first = Agent(id="first", model=Model(id="test-model"))
    second = Agent(id="second", model=Model(id="test-model"))
    os = AgentOS(id="studio", db=studio.db, agents=[first, second], goals=False)
    client = TestClient(os.get_app())
    with closing(first.model.get_client()):
        result = client.post("/components/second/copy", json={"new_agent_id": "clone", "name": "Clone"})
        assert result.status_code == 201, result.text
        assert second.model.client is None
        assert getattr(second.model, "api_key", None) is None
    assert "test-env-key" not in json.dumps(studio.db.get_latest_config("clone"))


@pytest.mark.parametrize("provider", ["mistral", "watsonx", "bedrock"])
@pytest.mark.asyncio
async def test_provider_client_caches_are_not_configuration(monkeypatch, provider):
    if provider == "mistral":
        pytest.importorskip("mistralai")
        from agno.models.mistral import MistralChat as Model

        monkeypatch.setenv("MISTRAL_API_KEY", "test-key")
        monkeypatch.setattr("agno.models.mistral.mistral.MistralClient", Mock(side_effect=lambda **kw: object()))
        field = "mistral_client"
    elif provider == "watsonx":
        pytest.importorskip("ibm_watsonx_ai")
        from agno.models.ibm import WatsonX as Model

        monkeypatch.setenv("IBM_WATSONX_API_KEY", "test-key")
        monkeypatch.setenv("IBM_WATSONX_PROJECT_ID", "test-project")
        monkeypatch.setenv("IBM_WATSONX_URL", "https://example.invalid")
        monkeypatch.setattr("agno.models.ibm.watsonx.ModelInference", Mock(side_effect=lambda **kw: object()))
        field = "model_client"
    else:
        pytest.importorskip("aioboto3")
        from agno.models.aws import AwsBedrock as Model

        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test-key")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-secret")
        monkeypatch.setenv("AWS_REGION", "us-east-1")
        field = "async_session"

    async def initialize(model):
        if provider == "bedrock":
            async with model.get_async_client():
                pass
        else:
            model.get_client()

    first, second = Model(id="test"), Model(id="test")
    await initialize(first)
    assert _same_model_settings(first, second)
    await initialize(second)
    assert _same_model_settings(first, second)
    assert not _same_model_settings(first, Model(id="test", **{field: object()}))


@pytest.mark.parametrize("same_id", [True, False])
def test_copy_nested_followup_model_after_use(studio, same_id):
    main = OpenAIResponses(id="gpt-5.6-luna", api_key="test-key")
    followup = OpenAIResponses(id=main.id if same_id else "suggestions", api_key="test-key")
    agent = Agent(
        id="original", model=main, followups=FollowupConfig(model=followup, max_followups=2, instructions="Use docs")
    )
    os = AgentOS(id="studio", db=studio.db, agents=[agent], goals=False)
    client = TestClient(os.get_app())
    with main.get_client(), followup.get_client():
        result = client.post("/components/original/copy", json={"new_agent_id": "clone", "name": "Clone"})
        assert result.status_code == 201, result.text
        draft = get_agent_by_id(studio.db, "clone", version=1, registry=os.registry, strict=True)
        assert draft.followups.model is (main if same_id else followup)
        assert draft.followups.instructions == "Use docs"
        assert draft.followups.max_followups == 2
        if same_id:
            followup.temperature = 0.3
            result = client.post("/components/original/copy", json={"new_agent_id": "other", "name": "Other"})
            assert result.status_code == 400
            assert studio.db.get_component("other") is None


@pytest.mark.parametrize("client_field", ["client", "async_client"])
def test_copy_refuses_to_substitute_an_injected_client(studio, client_field):
    first = Mock(base_url="https://first.example")
    second = Mock(base_url="https://second.example")
    source = studio.registry.agents[0]
    studio.registry.models[0] = OpenAIResponses(id=source.model.id, **{client_field: first})
    source.model = OpenAIResponses(id=source.model.id, **{client_field: second})
    result = json.loads(studio.copy_agent("original", "experiment", "Experiment"))
    assert not result["ok"]
    assert studio.db.get_component("experiment") is None
    source.model = OpenAIResponses(id=source.model.id, **{client_field: first})
    assert json.loads(studio.copy_agent("original", "experiment", "Experiment"))["ok"]


@pytest.mark.parametrize("setting", [{"temperature": 0.2}, {"api_key": "different-key"}])
def test_copy_rejects_conflicting_model_settings(studio, setting):
    source = studio.registry.agents[0]
    source.model = OpenAIResponses(id=source.model.id, **{"api_key": source.model.api_key, **setting})
    result = json.loads(studio.copy_agent("original", "experiment", "Experiment"))
    assert result["error"]["code"] == "invalid_request"
    assert "different settings" in result["error"]["message"]
    assert "different-key" not in str(result)
    assert studio.db.get_component("experiment") is None


def test_copy_warns_when_studio_provides_the_runtime_db(studio):
    source = studio.registry.agents[0]
    source.db = None
    source.session_state = None
    result = json.loads(studio.copy_agent("original", "experiment", "Experiment"))
    assert result["ok"], result
    assert len(result["warnings"]) == 1
    assert "save runs" in result["warnings"][0]
    assert get_agent_by_id(studio.db, "experiment", version=1, registry=studio.registry, strict=True).db is studio.db
    assert source.db is None


def test_copy_route_explains_how_to_declare_discovered_tools(studio):
    os = AgentOS(id="studio", db=studio.db, agents=studio.registry.agents, goals=False)
    client = TestClient(os.get_app())
    body = {"new_agent_id": "clone", "name": "Clone"}
    response = client.post("/components/original/copy", json=body)
    assert response.status_code == 403
    assert "Registry(tools=" in response.json()["detail"]
    os.registry.add_tool(lookup)
    assert client.post("/components/original/copy", json=body).status_code == 201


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


def test_instruction_edit_keeps_unavailable_page_context(studio):
    kb = Knowledge(name="Guide")
    kb.page_store = object()
    studio.registry.agents[0].context = kb.context(include_previous_query=True)
    studio.registry.add_knowledge(kb)
    assert json.loads(studio.copy_agent("original", "experiment", "Experiment"))["ok"]
    incomplete = Registry(models=studio.registry.models, dbs=[studio.db], tools=[lookup])
    editor = StudioTools(registry=incomplete, db=studio.db)
    assert json.loads(editor.edit_agent("experiment", instructions="Updated"))["ok"]
    assert not json.loads(editor.validate_component("experiment", version=2))["ok"]
    incomplete.add_knowledge(kb)
    assert json.loads(editor.validate_component("experiment", version=2))["ok"]
    edited = get_agent_by_id(studio.db, "experiment", version=2, registry=incomplete, strict=True)
    assert edited.context == studio.registry.agents[0].context
    assert edited.instructions == "Updated"


@pytest.mark.asyncio
async def test_copy_runs_the_matching_page_search_implementation(studio):
    kb = Knowledge(name="Guide")
    kb.page_store = object()
    kb.search_pages = Mock(return_value=SearchResult())
    kb.asearch_pages = AsyncMock(return_value=SearchResult())
    search = kb.search_tool(name="search_docs")
    studio.registry.add_tool(search)
    studio.registry.agents[0].tools = [search]
    assert json.loads(await studio.acopy_agent("original", "experiment", "Experiment"))["ok"]
    assert json.loads(studio.edit_agent("experiment", instructions="Updated"))["ok"]
    for version in (1, 2):
        agent = get_agent_by_id(studio.db, "experiment", version=version, registry=studio.registry, strict=True)
        async_tool = parse_tools(agent, agent.tools, agent.model, async_mode=True)[0]
        await async_tool.ainvoke(query="async")
        kb.asearch_pages.assert_awaited_once()
        kb.search_pages.assert_not_called()
        sync_tool = parse_tools(agent, agent.tools, agent.model)[0]
        sync_tool.invoke(query="sync")
        kb.search_pages.assert_called_once()
        kb.search_pages.reset_mock()
        kb.asearch_pages.reset_mock()


@pytest.mark.parametrize("guard", ["requires_confirmation", "external_execution"])
def test_async_tool_guard_survives_copy_and_edit(studio, guard):
    @tool(**{guard: True})
    async def alookup(query: str) -> str:
        return query

    kit = Toolkit(name="guide", tools=[lookup], async_tools=[(alookup, "lookup")])
    studio.registry.add_tool(kit)
    studio.registry.agents[0].tools = [kit]
    assert json.loads(studio.copy_agent("original", "experiment", "Experiment"))["ok"]
    assert json.loads(studio.edit_agent("experiment", instructions="Updated"))["ok"]
    for version in (1, 2):
        agent = get_agent_by_id(studio.db, "experiment", version=version, registry=studio.registry, strict=True)
        assert getattr(parse_tools(agent, agent.tools, agent.model, async_mode=True)[0], guard)
        assert not getattr(parse_tools(agent, agent.tools, agent.model)[0], guard)


def test_copy_route_explains_how_to_share_a_toolkit_instance(studio):
    calculator = CalculatorTools()
    source = studio.registry.agents[0]
    source.tools = [CalculatorTools()]
    os = AgentOS(id="studio", db=studio.db, agents=[source], registry=Registry(tools=[calculator]), goals=False)
    client = TestClient(os.get_app())
    body = {"new_agent_id": "clone", "name": "Clone"}

    response = client.post("/components/original/copy", json=body)
    assert response.status_code == 400
    assert "same toolkit instance" in response.json()["detail"]
    assert "Registry(tools=" in response.json()["detail"]
    assert studio.db.get_component("clone") is None

    source.tools = [calculator]
    assert client.post("/components/original/copy", json=body).status_code == 201


def test_copy_refuses_different_runtime_settings_on_the_same_callable(studio):
    async def alookup(query: str) -> str:
        return query

    shared = dict(name="guide", tools=[lookup], async_tools=[(alookup, "lookup")])
    studio.registry.add_tool(Toolkit(**shared))
    studio.registry.agents[0].tools = [Toolkit(**shared, stop_after_tool_call_tools=["lookup"])]
    result = json.loads(studio.copy_agent("original", "experiment", "Experiment"))
    assert not result["ok"]
    assert studio.db.get_component("experiment") is None


def test_copy_refuses_different_async_implementation(studio):
    async def first(query: str) -> str:
        return "first"

    async def second(query: str) -> str:
        return "second"

    studio.registry.add_tool(Toolkit(name="guide", tools=[lookup], async_tools=[(first, "lookup")]))
    studio.registry.agents[0].tools = [Toolkit(name="guide", tools=[lookup], async_tools=[(second, "lookup")])]
    result = json.loads(studio.copy_agent("original", "experiment", "Experiment"))
    assert not result["ok"]
    assert studio.db.get_component("experiment") is None


@pytest.mark.asyncio
async def test_copy_keeps_async_tool_hooks_and_stop_behavior(studio):
    async def alookup(query: str) -> str:
        return query

    kit = Toolkit(name="guide", tools=[lookup], async_tools=[(alookup, "lookup")])
    hook = AsyncMock()
    kit.async_functions["lookup"].pre_hook = hook
    kit.async_functions["lookup"].stop_after_tool_call = True
    studio.registry.add_tool(kit)
    studio.registry.agents[0].tools = [kit]
    assert json.loads(studio.copy_agent("original", "experiment", "Experiment"))["ok"]
    agent = get_agent_by_id(studio.db, "experiment", version=1, registry=studio.registry, strict=True)
    async_tool = parse_tools(agent, agent.tools, agent.model, async_mode=True)[0]
    assert async_tool.stop_after_tool_call
    await async_tool.ainvoke(query="docs")
    hook.assert_awaited_once()
    sync_tool = parse_tools(agent, agent.tools, agent.model)[0]
    assert not sync_tool.stop_after_tool_call
    assert sync_tool.pre_hook is None


@pytest.mark.parametrize("replacement", ["", "Other"])
def test_knowledge_edit_discloses_independent_page_context(studio, replacement):
    guide = Knowledge(name="Guide")
    guide.page_store = object()
    studio.registry.add_knowledge(guide)
    studio.registry.add_knowledge(Knowledge(name="Other"))
    source = studio.registry.agents[0]
    source.knowledge = guide
    source.context = guide.context(include_previous_query=True)
    assert json.loads(studio.copy_agent("original", "experiment", "Experiment"))["ok"]
    result = json.loads(studio.edit_agent("experiment", knowledge_name=replacement))
    assert result["ok"], result
    assert any("Guide" in warning for warning in result["warnings"])
    view = json.loads(studio.get_component("experiment"))["data"]
    assert view.get("knowledge_name") == (replacement or None)
    assert view["page_context_knowledge_name"] == "Guide"
    edited = get_agent_by_id(studio.db, "experiment", version=2, registry=studio.registry, strict=True)
    assert edited.context == source.context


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
