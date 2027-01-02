"""Deterministic token usage fixtures. No credentials or network required."""

from datetime import datetime, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

import pytest

from agno.agent import Agent
from agno.eval._observations import _judge_usage, _usage
from agno.eval.suite import CaseResult, SuiteResult
from agno.metrics import (
    MessageMetrics,
    RunMetrics,
    SessionMetrics,
    accumulate_eval_metrics,
    accumulate_model_metrics,
    merge_background_metrics,
)
from agno.models.message import Message
from agno.models.openai import OpenAIResponses
from agno.models.response import ModelResponse
from agno.pricing import ModelPricing, _price_usage, register_pricing
from agno.run.agent import RunOutput
from agno.run.team import TeamRunOutput
from tests.unit.models.test_model_call_metrics import ScriptedModel, _tool_call


def priced(provider="OpenAI", model="gpt-6.1-terra", **kwargs):
    usage = MessageMetrics(**kwargs)
    _price_usage(usage, provider, model)
    return usage


@pytest.mark.parametrize(
    "provider,model,expected",
    [
        ("Google", "gemini-3.1-flash-lite", 80 * 0.25 + 20 * 0.025 + 15 * 1.50),
        ("OpenAI Responses", "gpt-6.1-terra", 80 + 20 * 0.05 + 50),
        ("OpenAI Chat", "gpt-5.6", 80 * 5 + 20 * 0.50 + 300),
        ("OpenAI", "gpt-5.4-mini-2026-03-17", 80 * 0.75 + 20 * 0.075 + 45),
        ("Anthropic", "claude-sonnet-4-5-20250929", 100 * 3 + 20 * 0.3 + 150),
        ("Google", "models/gemini-2.5-flash", 80 * 0.30 + 20 * 0.03 + 15 * 2.50),
        ("Google", "gemini-3.7-flash", 80 * 1.50 + 20 * 0.15 + 15 * 7.50),
    ],
)
def test_usage_semantics(provider, model, expected):
    u = priced(provider, model, input_tokens=100, output_tokens=10, cache_read_tokens=20, reasoning_tokens=5)
    assert u.cost == pytest.approx(expected / 1e6)
    assert u.cost_source == "estimated" and u.priced_calls == 1


def openai_event(model, usage, tier=None, event="response.completed"):
    delta, _ = model._parse_provider_response_delta(
        NS(type=event, response=NS(usage=usage, service_tier=tier)), Message(role="assistant"), {}
    )
    return delta.response_usage


def test_responses_mixed_ttls():
    m = OpenAIResponses(id="gpt-6.1-terra")
    usage = openai_event(
        m,
        NS(
            input_tokens=12000,
            output_tokens=100,
            total_tokens=12100,
            input_tokens_details=NS(
                cached_tokens=4000,
                cache_write_tokens=7000,
                cache_write_tokens_details=NS(ttl_30m_tokens=5000, ttl_12h_tokens=2000),
            ),
            output_tokens_details=NS(reasoning_tokens=99),
        ),
    )
    assert usage.cost == pytest.approx((1000 + 4000 * 0.05 + 5000 * 1.25 + 2000 * 2.5 + 100 * 5) / 1e6)


def test_anthropic_mixed_ttls():
    pytest.importorskip("anthropic.types")
    from agno.models.anthropic import Claude

    usage = Claude(id="claude-sonnet-4-6")._get_metrics(
        NS(
            input_tokens=10,
            output_tokens=20,
            cache_read_input_tokens=50,
            cache_creation_input_tokens=100,
            cache_creation=NS(ephemeral_1h_input_tokens=40),
            server_tool_use=None,
        )
    )
    assert usage.cost == pytest.approx((10 * 3 + 20 * 15 + 50 * 0.30 + 60 * 3.75 + 40 * 6) / 1e6)


def test_google_thoughts_are_additional_output():
    pytest.importorskip("google.genai")
    from agno.models.google import Gemini

    usage = Gemini(id="gemini-2.5-flash")._get_metrics(
        NS(
            prompt_token_count=100,
            candidates_token_count=12,
            thoughts_token_count=15,
            cached_content_token_count=10,
            traffic_type=None,
        )
    )
    assert usage.cost == pytest.approx((90 * 0.30 + 10 * 0.03 + 27 * 2.50) / 1e6)


@pytest.mark.parametrize("tokens,rate", [(272000, 1), (272001, 2)])
def test_long_context_is_per_request(tokens, rate):
    assert priced(input_tokens=tokens).cost == pytest.approx(tokens * rate / 1e6)


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"total_tokens": 10},
        {"total_tokens": 10, "input_tokens": 5},
        {"input_tokens": -1},
        {"input_tokens": 2, "cache_read_tokens": 3},
        {"output_tokens": 1, "reasoning_tokens": 2},
        {"input_tokens": 2, "audio_input_tokens": 1},
        {"input_tokens": 10, "cache_write_tokens": 1, "provider_metrics": {"long_cache_write_tokens": 3}},
    ],
)
def test_insufficient_or_inconsistent_information(kwargs):
    usage = priced(**kwargs)
    assert usage.cost is None and usage.unpriced_calls == 1


@pytest.mark.parametrize(
    "provider,model", [("unknown", "gpt-6.1-terra"), ("OpenAI", "gpt-6.1-terra-custom"), ("Azure", "gpt-5.6")]
)
def test_no_guessing(provider, model):
    assert priced(provider, model, input_tokens=10).cost is None


@pytest.mark.parametrize("amount", [0.0, 0.29])
def test_provider_precedence(amount):
    usage = priced(cost=amount, input_tokens=1000)
    assert usage.cost_source == "provider" and usage.cost == amount
    assert MessageMetrics.from_dict(usage.to_dict()).cost == amount


def test_override_is_exact_and_removable():
    register_pricing("OpenAI", "private", ModelPricing(input=1, output=2, reasoning=3))
    try:
        assert priced("OpenAI Chat", "private", input_tokens=10, output_tokens=5, reasoning_tokens=3).cost == 23 / 1e6
        assert priced("OpenAI", "private", input_tokens=10, cache_read_tokens=1).cost is None
        assert priced("OpenAI", "private", input_tokens=1, cost=0.0).cost == 0
        assert priced("Other", "private", input_tokens=10).cost is None
    finally:
        register_pricing("OpenAI", "private", None)
    assert priced("OpenAI", "private", input_tokens=10).cost is None


@pytest.mark.parametrize("rate", [-1, float("nan"), float("inf")])
def test_invalid_rates(rate):
    with pytest.raises(ValueError):
        ModelPricing(rate, 1)


def accumulate(metrics, usage, role="model"):
    accumulate_model_metrics(ModelResponse(response_usage=usage), OpenAIResponses(id="gpt-6.1-terra"), role, metrics)


def test_partial_same_model_persistence_and_background():
    run = RunMetrics()
    accumulate(run, MessageMetrics(input_tokens=20))
    accumulate(run, MessageMetrics(total_tokens=500))
    assert run.details["model"][0].cost == pytest.approx(0.00002)
    assert _usage(run)["reader_cost"] is None
    copy = RunOutput.from_dict(RunOutput(metrics=run).to_dict()).metrics
    merged = RunMetrics()
    merge_background_metrics(merged, [copy])
    session = SessionMetrics()
    session.accumulate_from_run(merged)
    for item in (
        run,
        copy,
        merged,
        session,
        SessionMetrics.from_dict(session.to_dict()),
        copy + RunMetrics(),
        session + SessionMetrics(),
    ):
        assert item.cost == pytest.approx(0.00002)
        assert item.priced_calls == item.unpriced_calls == 1


def model(*responses):
    m = ScriptedModel(list(responses))
    m.id = "gpt-6.1-terra"
    m.provider = "OpenAI Responses"
    return m


def answer(cost=None):
    return ModelResponse(
        role="assistant",
        content="ok",
        response_usage=MessageMetrics(input_tokens=10, output_tokens=2, total_tokens=12, cost=cost),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("use_async", [True, False])
async def test_agent_tool_calls_and_nested_agent(stream, use_async):
    child = Agent(model=model(answer(0.05)), telemetry=False)
    inner = model(answer(0.02))

    def wait() -> str:
        """Get a second opinion."""
        inner.response(messages=[Message(role="user", content="hi")])
        return child.run("hello").content

    agent = Agent(model=model(_tool_call(MessageMetrics(cost=0.01)), answer()), tools=[wait], telemetry=False)
    if use_async:
        if stream:
            run = [x async for x in agent.arun("hi", stream=True, yield_run_output=True)][-1]
        else:
            run = await agent.arun("hi")
    elif stream:
        run = list(agent.run("hi", stream=True, yield_run_output=True))[-1]
    else:
        run = agent.run("hi")
    assert run.metrics.cost == pytest.approx(0.08002)
    assert run.metrics.priced_calls == 4 and run.metrics.cost_source == "mixed"
    assert sum(m.cost for m in run.metrics.details["tool_model"]) == pytest.approx(0.07)


@pytest.mark.parametrize("stream", [True, False])
def test_missing_second_usage_and_history(stream):
    from tests.unit.models.test_model_call_metrics import wait

    agent = Agent(
        model=model(_tool_call(MessageMetrics(cost=0.2)), ModelResponse(role="assistant", content="ok")),
        tools=[wait],
        telemetry=False,
    )
    result = list(agent.run("hi", stream=True, yield_run_output=True))[-1] if stream else agent.run("hi")
    assert result.metrics.cost == 0.2
    assert result.metrics.priced_calls == result.metrics.unpriced_calls == 1


def test_nested_team_and_session():
    from agno.session import TeamSession
    from agno.team import Team
    from agno.team._session import update_session_metrics

    leaf = RunOutput(run_id="leaf", metrics=RunMetrics(cost=0.3))
    sub = TeamRunOutput(run_id="sub", member_responses=[leaf], metrics=RunMetrics(cost=0.2))
    root = TeamRunOutput(run_id="root", member_responses=[sub, sub], metrics=RunMetrics(cost=0.1))
    root._include_member_metrics()
    root._include_member_metrics()
    assert root.metrics.cost == pytest.approx(0.6)
    saved = TeamRunOutput.from_dict(root.to_dict())
    session = TeamSession(session_id="s", session_data={}, runs=[leaf, sub, saved])
    update_session_metrics(Team(members=[]), session)
    assert session.session_data["session_metrics"]["cost"] == pytest.approx(0.6)


def test_nested_workflow_and_duplicate_names():
    from agno.workflow import StepOutput, Workflow
    from agno.workflow.types import WorkflowMetrics

    step = StepOutput(step_name="read", step_run_id="a", executor_type="agent", metrics=RunMetrics(cost=0.1))
    second = StepOutput(step_name="read", step_run_id="b", executor_type="team", metrics=RunMetrics(cost=0.2))
    wrapper = StepOutput(
        step_name="nested", steps=[step, second], executor_type="workflow", metrics=RunMetrics(cost=0.3)
    )
    totals = Workflow(name="offline", steps=[])._aggregate_workflow_metrics([wrapper, step])
    assert len(totals.steps) == 2 and totals.cost == pytest.approx(0.3)
    assert WorkflowMetrics.from_dict(totals.to_dict()).cost == pytest.approx(0.3)


def test_reader_followup_and_judges():
    run = RunMetrics()
    accumulate(run, MessageMetrics(cost=0.01))
    accumulate(run, MessageMetrics(cost=0.02), "followup_model")
    usage = _usage(run)
    assert usage["reader_cost"] == 0.03 and usage["followup_cost"] == 0.02
    judge = RunMetrics()
    accumulate(judge, MessageMetrics(cost=0.04))
    _judge_usage(usage, judge)
    accumulate_eval_metrics(judge, run, prefix="judge")
    assert run.cost == pytest.approx(0.07) and usage["total_cost"] == run.cost
    missing = RunMetrics(unpriced_calls=1)
    _judge_usage(usage, missing)
    accumulate_eval_metrics(missing, run, prefix="judge")
    assert usage["judge_cost"] is None and usage["total_cost"] is None and run.cost == pytest.approx(0.07)
    report = SuiteResult(results=[CaseResult(name="case", tags=(), usage=usage, metrics=run)])
    assert report.spend["followup_cost"]["subtotal"] == 0.02
    summary = report.spend["total_cost"]
    assert summary["subtotal"] is None and summary["call_subtotal"] == pytest.approx(0.07)
    assert summary["priced_calls"] == 3 and summary["unpriced_calls"] == 1


@pytest.mark.asyncio
async def test_embedding_batch_one_charge_and_tool_query():
    from agno.knowledge.embedder.openai import OpenAIEmbedder

    client = MagicMock()
    response = NS(
        data=[NS(embedding=[1.0]), NS(embedding=[0.5])],
        usage=NS(model_dump=lambda: {"prompt_tokens": 20, "total_tokens": 20}),
    )
    client.embeddings.create.return_value = response
    aclient = MagicMock()
    aclient.embeddings.create = AsyncMock(return_value=response)
    embedder = OpenAIEmbedder(openai_client=client, async_client=aclient)
    _, usage = embedder.get_embedding_and_usage("one")
    _, ausage = await embedder.async_get_embedding_and_usage("one")
    assert usage == ausage and usage["cost"] == pytest.approx(0.4 / 1e6)
    _, usages = await embedder.async_get_embeddings_batch_and_usage(["one", "two"])
    assert usages == [usage, None]

    def wait() -> str:
        """Look up a document."""
        embedder.get_embedding("query")
        return "done"

    run = Agent(model=model(_tool_call(MessageMetrics(cost=0.1)), answer(0.2)), tools=[wait], telemetry=False).run("hi")
    assert run.metrics.cost == pytest.approx(0.3 + 0.4 / 1e6)
    assert run.metrics.details["embedding"][0].priced_calls == 1


def test_trace_uses_persisted_amounts_and_incomplete_coverage():
    from agno.os.routers.traces.schemas import TraceDetail

    now = datetime.now(timezone.utc)

    def span(key, parent, kind, **attrs):
        return NS(
            span_id=key,
            parent_span_id=parent,
            name=key,
            status_code="OK",
            start_time=now,
            end_time=now,
            duration_ms=1,
            attributes={"openinference.span.kind": kind, **attrs},
        )

    spans = [
        span("root", None, "AGENT"),
        span("llm", "root", "LLM", **{"llm.cost.total": 0.5, "agno.cost.source": "estimated"}),
    ]
    tree = TraceDetail._build_span_tree(spans, 0, 0)
    assert tree[0].metadata["total_cost"] == 0.5 and tree[0].spans[0].metadata["cost_source"] == "estimated"
    spans.extend(
        [
            span("chain", "llm", "CHAIN"),
            span("client", "chain", "LLM", **{"llm.cost.total": 0.5}),
            span("root2", None, "TEAM"),
            span("embedding", "root2", "EMBEDDING", **{"llm.cost.total": 0.02}),
        ]
    )
    tree = TraceDetail._build_span_tree(spans, 0, 0)
    assert tree[0].metadata["total_cost"] == 0.5 and tree[0].metadata["priced_calls"] == 1
    assert tree[1].metadata["total_cost"] == 0.02
    spans.append(span("missing", "root", "LLM"))
    tree = TraceDetail._build_span_tree(spans, 0, 0)
    assert "total_cost" not in tree[0].metadata and tree[0].metadata["cost_subtotal"] == 0.5


def test_stream_fragments_are_one_request():
    from agno.models.base import MessageData

    m = model()
    stream = MessageData()
    for usage in [priced(input_tokens=200000), priced(input_tokens=100000, output_tokens=10)]:
        list(m._populate_stream_data(stream, ModelResponse(response_usage=usage)))
    output = RunOutput(metrics=RunMetrics())
    m._record_request(stream.response_metrics, output)
    assert output.metrics.priced_calls == 1
    assert output.metrics.cost == pytest.approx((300000 * 2 + 10 * 7.5) / 1e6)


def test_free_judge_and_unpriced_reader_are_independent():
    usage = _usage(RunMetrics(unpriced_calls=1))
    judge = RunMetrics()
    accumulate(judge, MessageMetrics(cost=0))
    _judge_usage(usage, judge)
    assert usage["judge_cost"] == 0 and usage["total_cost"] is None
    assert usage["cost_coverage"]["total"]["cost"] == 0


def test_followup_generation_and_sqlite_session(tmp_path):
    from agno.db.sqlite import SqliteDb

    followup = answer()
    followup.content = '{"suggestions":["What?","Why?","How?"]}'
    suggestions = model(followup)
    suggestions.id = "gpt-6-luna"
    agent = Agent(
        model=model(answer()),
        followups=True,
        followup_model=suggestions,
        telemetry=False,
        db=SqliteDb(db_file=str(tmp_path / "usage.db")),
    )
    run = agent.run("hi", session_id="one")
    saved = agent.get_session("one")
    assert run.followups == ["What?", "Why?", "How?"]
    for metrics in [
        run.metrics,
        saved.runs[0].metrics,
        SessionMetrics.from_dict(saved.session_data["session_metrics"]),
    ]:
        assert metrics.cost == pytest.approx(0.000022) and metrics.priced_calls == 2
        assert metrics.details["followup_model"][0].cost == pytest.approx(0.000002)


def test_real_otel_span_carries_estimate():
    pytest.importorskip("opentelemetry.sdk")
    from opentelemetry.sdk.trace import TracerProvider

    tracer = TracerProvider().get_tracer("offline")
    with tracer.start_as_current_span("model", attributes={"openinference.span.kind": "LLM"}) as span:
        openai_event(
            OpenAIResponses(id="gpt-6.1-terra"),
            NS(
                input_tokens=10,
                output_tokens=10,
                total_tokens=20,
                input_tokens_details=None,
                output_tokens_details=None,
            ),
        )
        assert span.attributes["llm.cost.total"] == pytest.approx(0.00006)
        assert span.attributes["agno.cost.source"] == "estimated"


def test_catalog_does_not_infer_nonstandard_tier():
    usage = MessageMetrics(input_tokens=10)
    _price_usage(usage, "OpenAI", "gpt-6.1-terra", tier="priority")
    assert usage.cost is None and usage.unpriced_calls == 1


def test_google_character_count_alone_is_not_a_token_count():
    from agno.knowledge.embedder._usage import _google_usage

    usage = _google_usage(NS(metadata=NS(billable_character_count=200)), "gemini-embedding-001")
    assert usage == {"billable_character_count": 200}


def test_offline_evaluation_prices_each_role_once():
    from agno.eval import Case, EvalSuite
    from agno.scorer.judge import JudgeScorer

    suggestions = answer()
    suggestions.content = '{"suggestions":["What?","Why?","How?"]}'
    followup = model(suggestions)
    followup.id = "gpt-6-luna"
    agent = Agent(model=model(answer()), followups=True, followup_model=followup, telemetry=False)
    verdict = answer()
    verdict.content = '{"passed":true,"reason":"ok"}'
    judge = model(verdict)
    judge.id = "gpt-5.6"
    judge.provider = "OpenAI Chat"
    result = EvalSuite(
        "offline", [Case("reader", "question")], agent=agent, scorers=[JudgeScorer(model=judge, criteria="correct")]
    ).run()
    case = result.results[0]
    assert case.error is None
    assert case.usage["reader_cost"] == pytest.approx(22 / 1e6)
    assert case.usage["followup_cost"] == pytest.approx(2 / 1e6)
    assert case.usage["judge_cost"] == pytest.approx(110 / 1e6)
    assert result.spend["total_cost"]["subtotal"] == pytest.approx(132 / 1e6)
    assert result.metrics.cost == pytest.approx(132 / 1e6)
    assert result.metrics.priced_calls == 3


@pytest.mark.parametrize("stream", [False, True])
def test_delegation_counts_member_once_in_team_and_session(stream):
    from agno.db.in_memory import InMemoryDb
    from agno.team import Team

    member = Agent(id="research", name="Research", model=model(answer(0.02)), telemetry=False)
    delegation = _tool_call(MessageMetrics(cost=0.01))
    delegation.tool_calls[0]["function"] = {
        "name": "delegate_task_to_member",
        "arguments": '{"member_id":"research","task":"answer"}',
    }
    team = Team(model=model(delegation, answer(0.03)), members=[member], db=InMemoryDb(), telemetry=False)
    if stream:
        run = list(team.run("hi", session_id="s", stream=True, yield_run_output=True))[-1]
    else:
        run = team.run("hi", session_id="s")
    assert run.metrics.cost == pytest.approx(0.06) and run.metrics.priced_calls == 3
    assert run.metrics.details["member_model"][0].cost == 0.02
    assert team.get_session("s").session_data["session_metrics"]["cost"] == pytest.approx(0.06)


def test_failed_judge_keeps_only_reader_subtotal(monkeypatch):
    from agno.eval import Case, EvalSuite
    from agno.scorer.judge import JudgeScorer

    agent = Agent(model=model(answer(0.01)), telemetry=False)
    monkeypatch.setattr(JudgeScorer, "_ascore_case", AsyncMock(side_effect=RuntimeError("judge failed")))
    judge = JudgeScorer(model=model(answer()), criteria="correct")
    result = EvalSuite("offline", [Case("reader", "question")], agent=agent, scorers=[judge]).run()
    case = result.results[0]
    assert "judge failed" in case.error
    assert case.usage["total_cost"] is None and case.metrics.cost == 0.01
    assert result.metrics.cost == 0.01 and result.metrics.unpriced_calls == 1
    assert result.spend["total_cost"]["call_subtotal"] == 0.01
    assert result.spend["total_cost"]["unpriced_calls"] == 1


def test_positional_metric_arguments_and_zero_cost_round_trip():
    from agno.metrics import ModelMetrics

    base = (1, 2, 3, 0, 0, 0, 0, 0, 0, 0)
    entry = ModelMetrics(*base, "deployment", "provider", {"key": 1})
    assert entry.id == "deployment" and entry.provider == "provider"
    details = {"model": [entry]}
    run = RunMetrics(*base, None, 0.1, 0.2, details, {"x": 1})
    assert run.time_to_first_token == 0.1 and run.duration == 0.2 and run.details == details
    assert run.additional_metrics == {"x": 1}
    session = SessionMetrics(*base, details, {"x": 1})
    assert session.details == details
    message = MessageMetrics(*base, None, 0.5, 0.1, {"test": 1})
    assert message.duration == 0.5 and message.provider_metrics == {"test": 1}
    for obj in (entry, message, run, session):
        assert type(obj).from_dict(obj.to_dict()).cost == 0
    assert run.to_dict()["details"]["model"][0]["cost"] == 0


def test_luna_long_context_includes_cache_hits_and_writes():
    u = priced(
        model="gpt-5.6-luna", input_tokens=272001, cache_read_tokens=270000, cache_write_tokens=2000, output_tokens=10
    )
    assert u.cost == pytest.approx((0.4 + 270000 * 0.04 + 2000 * 0.5 + 18) / 1e6)


def test_openai_actual_tier_ttl_and_incomplete_stream():
    m = OpenAIResponses(id="gpt-6.1-terra", request_params={"prompt_cache_options": {"ttl": "12h"}})
    usage = NS(
        input_tokens=100,
        output_tokens=10,
        total_tokens=110,
        input_tokens_details=NS(cached_tokens=None, cache_write_tokens=80),
        output_tokens_details=NS(reasoning_tokens=None),
    )
    assert openai_event(m, usage, event="response.incomplete").cost == pytest.approx(270 / 1e6)
    assert openai_event(m, usage, "priority").cost is None
    m.request_params = {"service_tier": "flex"}
    assert openai_event(m, usage).cost is None
    assert openai_event(m, usage, "default").cost == pytest.approx(170 / 1e6)
    usage.cost = 0.09
    assert openai_event(m, usage, "priority").cost == 0.09


def test_gemini_stream_snapshots_tool_tokens_and_final_usage_only():
    pytest.importorskip("google.genai")
    from google.genai.types import GenerateContentResponse, GenerateContentResponseUsageMetadata

    from agno.models.base import MessageData
    from agno.models.google import Gemini

    gemini = Gemini(id="gemini-2.5-flash", collect_metrics_on_completion=False)
    stream = MessageData()
    for tokens in (1, 5, 7):
        raw = GenerateContentResponse(
            usage_metadata=GenerateContentResponseUsageMetadata(
                prompt_token_count=30,
                tool_use_prompt_token_count=2,
                candidates_token_count=tokens,
                thoughts_token_count=3,
                cached_content_token_count=10,
            )
        )
        delta = gemini._parse_provider_response_delta(raw)
        list(gemini._populate_stream_data(stream, delta))
    u = stream.response_metrics
    assert u.total_tokens == 42 and u.input_tokens == 32 and u.output_tokens == 7
    assert u.cost == pytest.approx((22 * 0.3 + 10 * 0.03 + 10 * 2.5) / 1e6)
    assert u.priced_calls == 1
    audio = GenerateContentResponseUsageMetadata(
        prompt_token_count=30, prompt_tokens_details=[{"modality": "AUDIO", "token_count": 10}]
    )
    assert gemini._get_metrics(audio).cost is None
    assert (
        gemini._get_metrics(GenerateContentResponseUsageMetadata(prompt_token_count=30, service_tier="flex")).cost
        is None
    )


def test_google_sdk_embedding_token_fields_and_vertex(monkeypatch):
    from agno.knowledge.embedder._usage import _google_usage

    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)
    response = NS(usage_metadata=NS(model_dump=lambda **kw: {"prompt_token_count": 20, "total_token_count": 20}))
    assert _google_usage(response, "gemini-embedding-001")["cost"] == pytest.approx(3 / 1e6)
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    assert "cost" not in _google_usage(response, "gemini-embedding-001")


def test_local_cache_does_not_charge_followup_twice(tmp_path):
    suggestions = answer(0.02)
    suggestions.content = '{"suggestions":["What?","Why?","How?"]}'
    followup = model(suggestions)
    followup.cache_response = True
    followup.cache_dir = str(tmp_path)
    agent = Agent(model=model(answer(0.01), answer(0.01)), followups=True, followup_model=followup, telemetry=False)
    first = agent.run("hi")
    second = agent.run("hi")
    assert first.followups == second.followups and second.followups
    cached = followup._cached_response(answer(0.02).to_dict())
    assert cached.response_usage.input_tokens == 10
    assert cached.response_usage.cost is None
    assert first.metrics.cost == pytest.approx(0.03)
    assert second.metrics.cost == pytest.approx(0.01) and second.metrics.priced_calls == 1


def test_invalid_judge_verdict_keeps_reported_spend(monkeypatch):
    from agno.eval import Case, EvalSuite
    from agno.scorer.judge import JudgeScorer

    agent = Agent(model=model(answer(0.01)), telemetry=False)
    judge = JudgeScorer(model=model(answer()), criteria="correct")
    response = RunOutput(content="bad verdict", metrics=RunMetrics(cost=0.02, priced_calls=1, cost_source="provider"))
    monkeypatch.setattr(judge._evaluator, "arun", AsyncMock(return_value=response))
    result = EvalSuite("offline", [Case("reader", "question")], agent=agent, scorers=[judge]).run()
    case = result.results[0]
    assert case.error and "invalid response" in case.error
    assert case.usage["judge_cost"] == 0.02
    assert result.metrics.cost == pytest.approx(0.03)
    assert result.spend["total_cost"]["priced_calls"] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_interrupt_after_usage_keeps_one_charge(use_async):
    m = model(answer(0.1))
    output = RunOutput(metrics=RunMetrics())
    kwargs = dict(messages=[Message(role="user", content="hi")], run_response=output)
    if use_async:
        stream = m.aresponse_stream(**kwargs)
        await stream.__anext__()
        assert (await stream.__anext__()).content == "ok"
        await stream.aclose()
    else:
        stream = m.response_stream(**kwargs)
        next(stream)
        assert next(stream).content == "ok"
        stream.close()
    assert output.metrics.cost == 0.1 and output.metrics.priced_calls == 1


@pytest.mark.parametrize("nested_agent", [False, True])
def test_decision_inside_tool_counted_once(nested_agent):
    from tests.unit.agent.test_decision_agent import RESPONSE, FakeDecisionModel, Ticket

    decision = FakeDecisionModel(response={**RESPONSE, "usage": {"input_tokens": 120, "cost": 0.02}})
    child = Agent(model=decision, output_schema=Ticket, telemetry=False)

    def wait() -> str:
        """Classify the incoming ticket."""
        if nested_agent:
            return child.run("hello").content.area
        return decision.decide("hello", Ticket).output.area

    agent = Agent(model=model(_tool_call(MessageMetrics(cost=0.01)), answer(0.03)), tools=[wait], telemetry=False)
    run = agent.run("hi")
    assert run.metrics.cost == pytest.approx(0.06)
    assert run.metrics.priced_calls == 3


def test_chat_usage_only_chunk_with_reported_tier():
    from agno.models.openai import OpenAIChat

    m = OpenAIChat(id="gpt-6.1-terra", collect_metrics_on_completion=True)
    usage = NS(
        prompt_tokens=30,
        completion_tokens=2,
        total_tokens=32,
        prompt_tokens_details=None,
        completion_tokens_details=None,
    )
    chunk = NS(choices=[], usage=usage, service_tier="priority")
    assert m._parse_provider_response_delta(chunk).response_usage.unpriced_calls == 1
    chunk.service_tier = "default"
    assert m._parse_provider_response_delta(chunk).response_usage.cost == pytest.approx(40 / 1e6)


def test_tool_loop_with_explicit_memory_owner_counts_each_request_once():
    from agno.metrics import accumulate_tool_loop_metrics
    from agno.models._tool_metrics import _track_tool_calls

    helper = model(answer(0.02))
    metrics = RunMetrics()

    def calls():
        messages = [Message(role="user", content="remember this")]
        helper.response(messages=messages)
        accumulate_tool_loop_metrics(messages, helper, "memory_model", metrics)
        yield "ok"

    assert list(_track_tool_calls(calls(), metrics)) == ["ok"]
    assert metrics.cost == 0.02 and metrics.priced_calls == 1
    assert list(metrics.details) == ["memory_model"]


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_stream_fallback_before_first_chunk(use_async):
    from agno.exceptions import ModelProviderError
    from agno.models.fallback import FallbackConfig

    class Failing(ScriptedModel):
        def invoke_stream(self, **kwargs):
            raise ModelProviderError("unavailable", status_code=500)

        async def ainvoke_stream(self, **kwargs):
            raise ModelProviderError("unavailable", status_code=500)
            yield

    primary = Failing([])
    primary.retries = 0
    agent = Agent(model=primary, fallback_config=FallbackConfig(on_error=[model(answer(0.05))]), telemetry=False)
    if use_async:
        run = [x async for x in agent.arun("hi", stream=True, yield_run_output=True)][-1]
    else:
        run = list(agent.run("hi", stream=True, yield_run_output=True))[-1]
    assert run.metrics.cost == 0.05 and run.metrics.priced_calls == 1
    assert run.metrics.unpriced_calls == 0


@pytest.fixture
def reasoning_model(monkeypatch):
    def invoke(*args, **kwargs):
        return answer(0.02)

    async def ainvoke(*args, **kwargs):
        return answer(0.02)

    def stream(*args, **kwargs):
        yield answer(0.02)

    async def astream(*args, **kwargs):
        yield answer(0.02)

    monkeypatch.setattr(OpenAIResponses, "invoke", invoke)
    monkeypatch.setattr(OpenAIResponses, "ainvoke", ainvoke)
    monkeypatch.setattr(OpenAIResponses, "invoke_stream", stream)
    monkeypatch.setattr(OpenAIResponses, "ainvoke_stream", astream)
    return OpenAIResponses(id="gpt-5.6-luna")


def cost_suite(limit, **target):
    from agno.eval import Case, EvalSuite
    from agno.eval.metrics import Cost
    from agno.scorer import OutputScorer

    return EvalSuite(
        "cost", [Case("reader", "question")], **target, scorers=[OutputScorer()], metrics=[Cost(max_cost=limit)]
    )


def test_streamed_reasoning_gates_evaluation_spend(reasoning_model):
    agent = Agent(model=model(answer(0.03)), reasoning_model=reasoning_model, telemetry=False)
    report = cost_suite(0.04, agent=agent).run()
    assert report.results[0].error is None
    assert report.results[0].usage["reader_cost"] == pytest.approx(0.05)
    assert report.metrics.priced_calls == 2
    assert report.measurements[0].passed is False


@pytest.mark.parametrize("stream", [False, True])
def test_team_member_owns_reasoning_once(reasoning_model, stream):
    from agno.team import Team

    member = Agent(
        id="research", name="Research", model=model(answer(0.03)), reasoning_model=reasoning_model, telemetry=False
    )
    delegation = _tool_call(MessageMetrics(cost=0.01))
    delegation.tool_calls[0]["function"] = {
        "name": "delegate_task_to_member",
        "arguments": '{"member_id":"research","task":"answer"}',
    }
    team = Team(model=model(delegation, answer(0.04)), members=[member], telemetry=False)
    run = list(team.run("hi", stream=True, stream_events=True, yield_run_output=True))[-1] if stream else team.run("hi")
    assert run.metrics.cost == pytest.approx(0.10)
    assert run.metrics.priced_calls == 4


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_confirmed_tool_captures_nested_model(use_async):
    from agno.db.in_memory import InMemoryDb
    from agno.tools import tool

    inner = model(answer(0.02))

    @tool(requires_confirmation=True)
    def wait() -> str:
        """Get a second opinion."""
        return inner.response(messages=[Message(role="user", content="hi")]).content

    agent = Agent(
        model=model(_tool_call(MessageMetrics(cost=0.01)), answer(0.03)), tools=[wait], db=InMemoryDb(), telemetry=False
    )
    paused = await agent.arun("hi", session_id="s") if use_async else agent.run("hi", session_id="s")
    assert paused.is_paused
    paused.active_requirements[0].confirm()
    if use_async:
        run = await agent.acontinue_run(run_response=paused, session_id="s")
    else:
        run = agent.continue_run(run_response=paused, session_id="s")
    assert run.metrics.cost == pytest.approx(0.06)
    assert run.metrics.priced_calls == 3


def test_interactions_audio_keeps_usage_without_text_estimate():
    sdk = pytest.importorskip("google.genai.interactions")
    from agno.models.google.gemini_interactions import GeminiInteractions

    usage = sdk.Usage(
        total_input_tokens=10000,
        total_output_tokens=100,
        total_tokens=10100,
        input_tokens_by_modality=[sdk.ModalityTokens(modality="audio", tokens=10000)],
    )
    metrics = GeminiInteractions(id="gemini-3.1-flash-lite")._get_metrics(usage)
    assert metrics.audio_input_tokens == 10000 and metrics.audio_total_tokens == 10000
    assert metrics.cost is None and metrics.unpriced_calls == 1


@pytest.mark.parametrize("model_id,rate", [("claude-opus-5-6", 4), ("claude-sonnet-5-6", 2)])
def test_current_claude_rates(model_id, rate):
    assert priced("Anthropic", model_id, input_tokens=100, output_tokens=10).cost == pytest.approx(150 * rate / 1e6)


@pytest.mark.parametrize("ordinary,multiplier", [(10000, 1), (10001, 5)])
def test_haiku_context_counts_reads_and_writes(ordinary, multiplier):
    usage = priced(
        "Anthropic",
        "claude-haiku-5-5",
        input_tokens=ordinary,
        cache_read_tokens=80000,
        cache_write_tokens=10000,
        output_tokens=100,
    )
    assert usage.cost == pytest.approx((ordinary * 0.1 + 800 + 1250 + 50) * multiplier / 1e6)


def test_ada_and_gemini_alias():
    assert priced("OpenAI", "text-embedding-ada-002", input_tokens=20).cost == pytest.approx(2 / 1e6)
    for model_id in ("gemini-3.7-flash", "gemini-3.8-flash"):
        assert priced(
            "Google", model_id, input_tokens=100, cache_read_tokens=10, output_tokens=5
        ).cost == pytest.approx((135 + 1.5 + 37.5) / 1e6)


@pytest.mark.parametrize("shared_db", [True, False])
def test_tool_child_charged_once_in_daily_rollup(shared_db):
    from agno.db.in_memory import InMemoryDb
    from agno.db.utils import metrics_nested_run_ids

    db = InMemoryDb()
    child = Agent(id="child", model=model(answer(0.05)), db=db if shared_db else InMemoryDb(), telemetry=False)
    children = []

    def wait() -> str:
        """Consult the child agent."""
        child_run = child.run("hi")
        children.append(child_run)
        return child_run.content

    call = _tool_call(MessageMetrics(input_tokens=10, output_tokens=2, total_tokens=12, cost=0.01))
    agent = Agent(id="parent", model=model(call, answer(0.03)), tools=[wait], db=db, telemetry=False)
    run = agent.run("hi")
    assert run.metrics.input_tokens == 30 and run.metrics.cost == pytest.approx(0.09)
    assert children[0].run_id in metrics_nested_run_ids([{"run_data": run.to_dict()}])
    daily = db.calculate_metrics()[0]
    assert daily["token_metrics"]["input_tokens"] == 30
    assert daily["token_metrics"]["cost"] == pytest.approx(0.09)
    assert sum(entry["cost"] for entry in daily["model_metrics"]) == pytest.approx(0.09)
    assert daily["agent_runs_count"] == (2 if shared_db else 1)


@pytest.mark.parametrize("sqlite", [True, False])
def test_known_spend_survives_legacy_history_and_unpriced_embedding(tmp_path, sqlite):
    from agno.db.in_memory import InMemoryDb
    from agno.db.sqlite import SqliteDb
    from agno.knowledge.embedder.openai import OpenAIEmbedder

    embedder = OpenAIEmbedder(id="unknown", openai_client=embedding_client())

    def wait() -> str:
        """Look up a document."""
        embedder.get_embedding("hi")
        return "done"

    db = SqliteDb(db_file=str(tmp_path / "cost.db")) if sqlite else InMemoryDb()
    agent = Agent(
        id="reader",
        user_id="u",
        model=model(_tool_call(MessageMetrics(cost=0.1)), answer(0.2)),
        tools=[wait],
        db=db,
        telemetry=False,
    )
    run = agent.run("hi")
    assert run.metrics.cost == pytest.approx(0.3) and run.metrics.unpriced_calls == 1
    daily = db.calculate_metrics()[0]["token_metrics"]
    assert daily["cost"] == pytest.approx(0.3)
    assert daily["priced_calls"] == 2 and daily["unpriced_calls"] == 1
    by_owner = db.get_metrics(user_id="u")[0][0]["token_metrics"]
    assert by_owner["priced_calls"] == 2 and by_owner["unpriced_calls"] == 1
    session = SessionMetrics.from_dict({"input_tokens": 10, "total_tokens": 10})
    session.accumulate_from_run(run.metrics)
    assert session.cost == pytest.approx(0.3) and session.unpriced_calls == 2
    usage = _usage(run.metrics)
    assert usage["reader_cost"] is None and usage["total_cost"] is None
    assert usage["cost_coverage"]["reader"]["cost"] == pytest.approx(0.3)


def test_partially_priced_followups_and_judge_are_not_totals():
    reader = RunMetrics()
    accumulate(reader, MessageMetrics(cost=0.1))
    accumulate(reader, MessageMetrics(cost=0.2), "followup_model")
    accumulate(reader, MessageMetrics(total_tokens=5), "followup_model")
    usage = _usage(reader)
    judge = RunMetrics(cost=0.4, priced_calls=1, unpriced_calls=1)
    _judge_usage(usage, judge)
    assert all(usage[role] is None for role in ("reader_cost", "followup_cost", "judge_cost", "total_cost"))
    spend = SuiteResult(results=[CaseResult(name="case", tags=(), usage=usage)]).spend
    assert spend["total_cost"]["call_subtotal"] == pytest.approx(0.7)
    assert spend["total_cost"]["unpriced_calls"] == 2


@pytest.mark.parametrize("store_outputs", [False, True])
@pytest.mark.parametrize("storage", ["shared", "separate", "none"])
@pytest.mark.parametrize("use_async", [True, False])
@pytest.mark.asyncio
@pytest.mark.parametrize("function_step", [False, True])
async def test_workflow_tool_owns_step_usage(storage, use_async, store_outputs, function_step):
    from agno.db.in_memory import InMemoryDb
    from agno.tools.workflow import WorkflowTools
    from agno.workflow import Step, StepOutput, Workflow

    db = InMemoryDb()
    reader = Agent(model=model(answer(0.05)), telemetry=False)

    def read(step_input):
        run = reader.run("read")
        return StepOutput(content=run.content, metrics=run.metrics)

    workflow = Workflow(
        name="Consult",
        store_executor_outputs=store_outputs,
        steps=[Step(name="step", executor=read) if function_step else Step(name="step", agent=reader)],
        db=db if storage == "shared" else InMemoryDb() if storage == "separate" else None,
        telemetry=False,
    )
    call = _tool_call(MessageMetrics(input_tokens=10, output_tokens=2, total_tokens=12, cost=0.01))
    call.tool_calls[0]["function"].update(name="run_workflow", arguments='{"input":{"input_data":"hello"}}')
    agent = Agent(
        model=model(call, answer(0.03)), tools=[WorkflowTools(workflow, async_mode=use_async)], db=db, telemetry=False
    )
    if use_async:
        report = await cost_suite(0.06, agent=agent).arun()
        assert report.results[0].error is None and report.measurements[0].passed is False
        assert report.results[0].usage["reader_cost"] == pytest.approx(0.09)
        run = report.results[0]
    else:
        run = agent.run("hi")
    assert run.metrics.cost == pytest.approx(0.09) and run.metrics.priced_calls == 3
    daily = db.calculate_metrics()[0]["token_metrics"]
    assert daily["cost"] == pytest.approx(0.09) and daily["input_tokens"] == 30
    assert daily["priced_calls"] == 3


def embedding_client():
    client = MagicMock()
    client.embeddings.create.return_value = NS(
        data=[NS(embedding=[1.0])], usage=NS(model_dump=lambda: {"prompt_tokens": 20, "total_tokens": 20})
    )
    return client


@pytest.mark.parametrize("as_team", [True, False])
@pytest.mark.parametrize("use_async", [True, False])
@pytest.mark.asyncio
async def test_knowledge_context_bills_embedding(as_team, use_async):
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.team import Team

    embedder = OpenAIEmbedder(id="text-embedding-ada-002", openai_client=embedding_client())

    def retrieve(query, **kwargs):
        embedder.get_embedding(query)
        return [{"content": "context"}]

    opts = dict(model=model(answer(0.03)), knowledge_retriever=retrieve, add_knowledge_to_context=True, telemetry=False)
    target = Team(members=[], **opts) if as_team else Agent(**opts)
    run = await target.arun("hi") if use_async else target.run("hi")
    assert run.references
    assert run.metrics.cost == pytest.approx(0.030002)
    assert run.metrics.details["embedding"][0].priced_calls == 1


def test_unpriced_context_blocks_gate_but_preserves_suite_spend():
    from agno.knowledge.embedder.openai import OpenAIEmbedder

    embedder = OpenAIEmbedder(id="uncatalogued", openai_client=embedding_client())

    async def retrieve(query, **kwargs):
        await embedder.async_get_embedding(query)
        return [{"content": "context"}]

    agent = Agent(
        model=model(answer(0.03)), knowledge_retriever=retrieve, add_knowledge_to_context=True, telemetry=False
    )
    report = cost_suite(0.04, agent=agent).run()
    assert report.results[0].error is None
    assert report.results[0].usage["reader_cost"] is None
    assert not report.measurements[0].passed
    assert report.spend["total_cost"]["subtotal"] is None
    assert report.metrics.cost == 0.03 and report.metrics.unpriced_calls == 1


@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("shared", [True, False])
def test_persisted_reasoning_agent_counted_once(reasoning_model, tmp_path, stream, shared):
    from agno.db.sqlite import SqliteDb

    db = SqliteDb(db_file=str(tmp_path / "parent.db"))
    reasoner = Agent(
        id="reasoner",
        model=reasoning_model,
        db=db if shared else SqliteDb(db_file=str(tmp_path / "child.db")),
        telemetry=False,
    )
    agent = Agent(
        id="reader",
        model=model(answer(0.03)),
        reasoning_agent=reasoner,
        reasoning_model=reasoning_model,
        db=db,
        telemetry=False,
    )
    run = list(agent.run("hi", stream=True, yield_run_output=True))[-1] if stream else agent.run("hi")
    assert run.metrics.cost == pytest.approx(0.05)
    daily = db.calculate_metrics()[0]
    assert daily["agent_runs_count"] == (2 if shared else 1)
    assert daily["token_metrics"]["cost"] == pytest.approx(0.05)
    assert daily["token_metrics"]["priced_calls"] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_streamed_task_team_includes_summary(use_async):
    from agno.db.in_memory import InMemoryDb
    from agno.session.summary import SessionSummaryManager
    from agno.team import Team

    summary = answer(0.05)
    summary.content = '{"summary":"hello","topics":["greeting"]}'
    team = Team(
        model=model(answer(0.01), answer(0.02)),
        members=[Agent(name="helper", model=model(), telemetry=False)],
        mode="tasks",
        db=InMemoryDb(),
        enable_session_summaries=True,
        session_summary_manager=SessionSummaryManager(model=model(summary)),
        telemetry=False,
    )
    if use_async:
        report = await cost_suite(0.04, team=team).arun()
        assert report.results[0].error is None and report.measurements[0].passed is False
        assert report.results[0].usage["reader_cost"] == pytest.approx(0.08)
        run = report.results[0]
    else:
        run = list(team.run("hi", stream=True, yield_run_output=True))[-1]
    assert run.metrics.cost == pytest.approx(0.08) and run.metrics.priced_calls == 3


@pytest.mark.parametrize("last_charge,passed", [(0.2, True), (0.200000001, False)])
def test_eval_cost_inclusive_limit(last_charge, passed):
    from tests.unit.models.test_model_call_metrics import wait

    agent = Agent(model=model(_tool_call(MessageMetrics(cost=0.1)), answer(last_charge)), tools=[wait], telemetry=False)
    report = cost_suite(0.3, agent=agent).run()
    assert report.results[0].error is None
    assert report.measurements[0].passed is passed


def test_openai_compatible_endpoints_require_explicit_prices(monkeypatch):
    from agno.models.cometapi import CometAPI
    from agno.models.openai import OpenAIChat
    from agno.models.openai.like import OpenAILike
    from agno.pricing import _price_model_usage

    endpoint = "http://localhost:8000/v1"
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)

    def request(model, cost=None):
        return _price_model_usage(model, MessageMetrics(input_tokens=100, total_tokens=100, cost=cost))

    custom = OpenAIChat(id="gpt-5-mini", base_url=endpoint)
    for client in (
        custom,
        CometAPI(api_key="offline"),
        OpenAILike(id=custom.id, base_url=endpoint),
        OpenAIResponses(id=custom.id, client_params={"base_url": endpoint}),
    ):
        assert request(client).unpriced_calls == 1
        assert request(client, 0.123).cost == 0.123
    official = OpenAIChat(id=custom.id, base_url="https://api.openai.com/v1/")
    assert request(official).priced_calls == 1
    monkeypatch.setenv("OPENAI_BASE_URL", endpoint)
    assert request(OpenAIResponses(id=custom.id)).cost is None
    register_pricing("OpenAI", custom.id, ModelPricing(1, 2))
    try:
        assert request(custom).cost == pytest.approx(0.0001)
    finally:
        register_pricing("OpenAI", custom.id, None)


@pytest.mark.asyncio
async def test_openai_compatible_embedding_custom_price():
    from agno.knowledge.embedder.openai import OpenAIEmbedder

    embedder = OpenAIEmbedder(base_url="http://localhost:8000/v1", openai_client=embedding_client())
    _, usage = embedder.get_embedding_and_usage("query")
    assert "cost" not in usage
    _, batch = await embedder.async_get_embeddings_batch_and_usage(["query"])
    assert "cost" not in batch[0]
    register_pricing("OpenAI", embedder.id, ModelPricing(1, 0))
    try:
        _, usage = await embedder.async_get_embedding_and_usage("query")
        assert usage["cost"] == pytest.approx(0.00002)
    finally:
        register_pricing("OpenAI", embedder.id, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_failed_stream_after_content_counts_one_unpriced_request(use_async):
    from agno.exceptions import ModelProviderError

    class Interrupted(ScriptedModel):
        def invoke_stream(self, **kwargs):
            yield ModelResponse(role="assistant", content="partial")
            raise ModelProviderError("interrupted", status_code=500)

        async def ainvoke_stream(self, **kwargs):
            yield ModelResponse(role="assistant", content="partial")
            raise ModelProviderError("interrupted", status_code=500)

    provider = Interrupted([])
    provider.retries = 0
    output = RunOutput(metrics=RunMetrics())
    kwargs = dict(messages=[Message(role="user", content="hi")], run_response=output)
    with pytest.raises(ModelProviderError):
        if use_async:
            async for _ in provider.aresponse_stream(**kwargs):
                pass
        else:
            list(provider.response_stream(**kwargs))
    assert output.metrics.unpriced_calls == 1 and output.metrics.cost is None


@pytest.mark.parametrize("sqlite", [False, True])
@pytest.mark.parametrize("store_outputs", [False, True])
@pytest.mark.parametrize("nested", [True, False])
def test_workflow_rollup_uses_step_usage_once(tmp_path, sqlite, store_outputs, nested):
    from agno.db.in_memory import InMemoryDb
    from agno.db.sqlite import SqliteDb
    from agno.workflow import Step, Workflow

    db = SqliteDb(db_file=str(tmp_path / "workflow.db")) if sqlite else InMemoryDb()
    workflow = Workflow(
        name="Consult",
        steps=[Step(name="step", agent=Agent(model=model(answer(0.05)), telemetry=False))],
        db=db,
        store_executor_outputs=store_outputs,
        telemetry=False,
    )
    if nested:
        workflow = Workflow(
            name="Outer",
            steps=[Step(name="inner", workflow=workflow)],
            db=db,
            store_executor_outputs=store_outputs,
            telemetry=False,
        )
    run = workflow.run("hello")
    assert run.metrics.cost == 0.05 and bool(run.step_executor_runs) == store_outputs
    leaf = run.step_results[0].steps[0] if nested else run.step_results[0]
    assert run.metrics.steps["step"].step_run_id == leaf.step_run_id
    daily = db.calculate_metrics()[0]
    assert daily["token_metrics"]["cost"] == pytest.approx(0.05)
    assert daily["token_metrics"]["input_tokens"] == 10 and daily["token_metrics"]["priced_calls"] == 1
    assert sum(m["cost"] for m in daily["model_metrics"]) == pytest.approx(0.05)


@pytest.mark.parametrize("provider", ["anthropic", "google"])
def test_custom_catalog_endpoint_requires_override(provider):
    from agno.pricing import _price_model_usage

    url = "https://gateway.test"
    if provider == "anthropic":
        pytest.importorskip("anthropic.types")
        from agno.models.anthropic import Claude

        client = Claude(id="claude-sonnet-4-5", api_key="offline", client_params={"base_url": url})
    else:
        pytest.importorskip("google.genai")
        from agno.models.google import Gemini

        client = Gemini(id="gemini-2.5-flash", api_key="offline", client_params={"http_options": {"base_url": url}})
    assert _price_model_usage(client, MessageMetrics(input_tokens=100)).unpriced_calls == 1
    # A supplied SDK client may resolve an endpoint without Agno's client_params.
    client.get_client()
    client.client_params = None
    assert _price_model_usage(client, MessageMetrics(input_tokens=100)).unpriced_calls == 1
    assert _price_model_usage(client, MessageMetrics(cost=0.05)).cost == 0.05
    register_pricing(provider, client.id, ModelPricing(1, 2))
    try:
        assert _price_model_usage(client, MessageMetrics(input_tokens=100)).cost == pytest.approx(0.0001)
    finally:
        register_pricing(provider, client.id, None)


def test_real_sdk_custom_openai_client_and_embedding():
    import httpx
    from openai import OpenAI

    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.models.openai import OpenAIChat
    from agno.pricing import _price_model_usage

    def respond(request):
        return httpx.Response(
            200,
            json={
                "object": "list",
                "model": "text-embedding-3-small",
                "data": [{"object": "embedding", "index": 0, "embedding": [1.0]}],
                "usage": {"prompt_tokens": 20, "total_tokens": 20},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        client = OpenAI(api_key="offline", base_url="https://gateway.test/v1", http_client=http)
        chat = OpenAIChat(id="gpt-5-mini", client=client)
        assert _price_model_usage(chat, MessageMetrics(input_tokens=100)).unpriced_calls == 1
        embedder = OpenAIEmbedder(openai_client=client)
        _, usage = embedder.get_embedding_and_usage("hello")
        assert usage["prompt_tokens"] == 20 and "cost" not in usage


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("scenario", ["custom", "before", "partial", "reported"])
async def test_real_sdk_stream_retry_coverage(use_async, scenario):
    import json

    import httpx
    from openai import AsyncOpenAI, OpenAI

    attempts = 0
    endpoint = "https://gateway.test/v1" if scenario == "custom" else "https://api.openai.com/v1"
    text = {
        "type": "response.output_text.delta",
        "delta": "ok",
        "item_id": "msg",
        "output_index": 0,
        "content_index": 0,
    }
    completed = {
        "type": "response.completed",
        "response": {
            "id": "resp",
            "object": "response",
            "model": "gpt-5-mini",
            "status": "completed",
            "output": [],
            "usage": {
                "input_tokens": 16000,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": 0,
                "output_tokens_details": {"reasoning_tokens": 0},
                "total_tokens": 16000,
            },
        },
    }

    def respond(request):
        nonlocal attempts
        attempts += 1
        events = [text, completed]
        if attempts == 1 and scenario != "custom":
            events = events[: {"before": 0, "partial": 1, "reported": 2}[scenario]]
            events.append({"error": {"message": "interrupted"}})
        content = "".join("data: " + json.dumps(event) + "\n\n" for event in events)
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=content)

    opts = dict(api_key="offline", base_url=endpoint, max_retries=0)
    settings = dict(id="gpt-5-mini", retries=1, delay_between_retries=0)
    if use_async:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            provider = OpenAIResponses(**settings, async_client=AsyncOpenAI(http_client=http, **opts))
            report = await cost_suite(0.01, agent=Agent(model=provider, telemetry=False)).arun()
            assert report.results[0].error is None
            assert report.measurements[0].passed is (scenario in ("before", "reported"))
            metrics = report.metrics
    else:
        with httpx.Client(transport=httpx.MockTransport(respond)) as http:
            provider = OpenAIResponses(**settings, client=OpenAI(http_client=http, **opts))
            agent = Agent(model=provider, telemetry=False)
            metrics = list(agent.run("hi", stream=True, yield_run_output=True))[-1].metrics
    assert attempts == (1 if scenario == "custom" else 2)
    expected = {"custom": (0, 1), "before": (1, 0), "partial": (1, 1), "reported": (2, 0)}
    assert (metrics.priced_calls, metrics.unpriced_calls) == expected[scenario]
    if scenario == "custom":
        assert metrics.cost is None
    else:
        assert metrics.input_tokens == 16000 * metrics.priced_calls
        assert metrics.cost == pytest.approx(0.004 * metrics.priced_calls)


def _failing_step():
    from agno.workflow import Step
    from agno.workflow.types import HumanReview, OnError

    def fail(step_input):
        raise RuntimeError("step failed")

    return Step(name="publish", executor=fail, max_retries=0, human_review=HumanReview(on_error=OnError.fail))


@pytest.mark.asyncio
@pytest.mark.parametrize("sqlite", [True, False])
@pytest.mark.parametrize("store_outputs", [True, False])
@pytest.mark.parametrize("use_async", [True, False])
@pytest.mark.parametrize("stream", [True, False])
async def test_workflow_termination_keeps_completed_step_cost(tmp_path, sqlite, store_outputs, use_async, stream):
    from agno.db.in_memory import InMemoryDb
    from agno.db.sqlite import SqliteDb
    from agno.run.base import RunStatus
    from agno.workflow import Step, Workflow

    db = SqliteDb(db_file=str(tmp_path / "failed.db")) if sqlite else InMemoryDb()
    workflow = Workflow(
        id="job",
        db=db,
        telemetry=False,
        store_executor_outputs=store_outputs,
        steps=[
            Step(name="read", agent=Agent(model=model(answer(0.05)), telemetry=False)),
            _failing_step(),
        ],
    )
    opts = dict(session_id="s", run_id="r", stream=stream)
    with pytest.raises(RuntimeError, match="step failed"):
        if use_async:
            if stream:
                async for _ in workflow.arun("hi", **opts):
                    pass
            else:
                await workflow.arun("hi", **opts)
        elif stream:
            list(workflow.run("hi", **opts))
        else:
            workflow.run("hi", **opts)

    run = workflow.get_run("r", session_id="s")
    assert run.status == RunStatus.error and run.step_results[0].metrics.cost == 0.05
    assert run.metrics.cost == 0.05 and run.metrics.totals.priced_calls == 1
    assert workflow.get_session_metrics("s").cost == 0.05
    daily = db.calculate_metrics()[0]["token_metrics"]
    assert daily["cost"] == 0.05 and daily["priced_calls"] == 1 and daily["total_tokens"] == 12


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [True, False])
@pytest.mark.parametrize("decision", ["reject", "confirm", "confirm_then_fail"])
async def test_workflow_termination_after_confirmation(use_async, decision):
    from agno.db.in_memory import InMemoryDb
    from agno.run.base import RunStatus
    from agno.workflow import Step, Workflow
    from agno.workflow.types import HumanReview, OnReject

    db = InMemoryDb()
    steps = [
        Step(name="read", agent=Agent(model=model(answer(0.05)), telemetry=False)),
        Step(
            name="check",
            agent=Agent(model=model(answer(0.02)), telemetry=False),
            human_review=HumanReview(requires_confirmation=True, on_reject=OnReject.cancel),
        ),
    ]
    if decision == "confirm_then_fail":
        steps.append(_failing_step())
    workflow = Workflow(id="job", steps=steps, db=db, store_executor_outputs=False, telemetry=False)
    if use_async:
        paused = await workflow.arun("hi", session_id="s")
    else:
        paused = workflow.run("hi", session_id="s")
    assert paused.status == RunStatus.paused
    saved = workflow.get_run(paused.run_id, session_id="s")
    requirement = saved.steps_requiring_confirmation[0]
    if decision == "reject":
        requirement.reject()
    else:
        requirement.confirm()

    async def resume():
        return await workflow.acontinue_run(saved) if use_async else workflow.continue_run(saved)

    if decision == "confirm_then_fail":
        with pytest.raises(RuntimeError, match="step failed"):
            await resume()
        run = workflow.get_run(paused.run_id, session_id="s")
        assert run.status == RunStatus.error
    else:
        run = await resume()
        assert run.status == (RunStatus.cancelled if decision == "reject" else RunStatus.completed)
    expected = 0.05 if decision == "reject" else 0.07
    assert run.metrics.cost == pytest.approx(expected)
    assert workflow.get_session_metrics("s").cost == pytest.approx(expected)
    daily = db.calculate_metrics()[0]["token_metrics"]
    assert daily["cost"] == pytest.approx(expected)
    assert daily["priced_calls"] == (1 if decision == "reject" else 2)


@pytest.mark.parametrize("sqlite", [True, False])
@pytest.mark.parametrize("store_outputs", [True, False])
@pytest.mark.parametrize("nested", [True, False])
@pytest.mark.parametrize("store_reader", ["explicit", "implicit", None])
def test_mixed_function_steps_bill_each_model_once(tmp_path, sqlite, store_outputs, nested, store_reader):
    from agno.db.in_memory import InMemoryDb
    from agno.db.sqlite import SqliteDb
    from agno.workflow import Step, StepOutput, Workflow

    db = SqliteDb(db_file=str(tmp_path / "mixed.db")) if sqlite else InMemoryDb()
    reader = Agent(model=model(answer(0.05)), db=db if store_reader else None, telemetry=False)

    def read(step_input):
        result = reader.run("read")
        return StepOutput(
            content=result.content,
            metrics=result.metrics,
            step_run_id=result.run_id if store_reader == "explicit" else None,
        )

    workflow = Workflow(
        name="Review",
        db=db,
        telemetry=False,
        store_executor_outputs=store_outputs,
        steps=[
            Step(name="read", executor=read),
            Step(name="check", agent=Agent(model=model(answer(0.02)), telemetry=False)),
        ],
    )
    if nested:
        workflow = Workflow(
            name="Outer",
            db=db,
            steps=[Step(name="review", workflow=workflow)],
            store_executor_outputs=store_outputs,
            telemetry=False,
        )
    run = workflow.run("hi")
    assert run.metrics.cost == pytest.approx(0.07)
    daily = db.calculate_metrics()[0]
    assert daily["token_metrics"]["cost"] == pytest.approx(0.07)
    assert daily["token_metrics"]["priced_calls"] == 2 and daily["token_metrics"]["total_tokens"] == 24
    assert sum(m["cost"] for m in daily["model_metrics"]) == pytest.approx(0.07)


async def _run_workflow(workflow, use_async, stream, paused=None):
    if paused:
        fn = workflow.acontinue_run if use_async else workflow.continue_run
        result = fn(paused, stream=stream)
        if use_async:
            result = await result
    else:
        fn = workflow.arun if use_async else workflow.run
        result = fn("hi", session_id="s", run_id="r", stream=stream)
    if stream:
        if use_async:
            async for _ in result:
                pass
        else:
            list(result)
    elif use_async and not paused:
        await result
    return workflow.get_run("r", session_id="s")


def _check_workflow_cost(workflow, run, expected, calls):
    for metrics in (run.metrics.totals, workflow.get_session_metrics("s")):
        assert metrics.cost == pytest.approx(expected)
        assert metrics.priced_calls == calls
    daily = workflow.db.calculate_metrics()[0]["token_metrics"]
    assert daily["cost"] == pytest.approx(expected)
    assert daily["priced_calls"] == calls and daily["total_tokens"] == 12 * calls


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [True, False])
@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("store_outputs", [True, False])
@pytest.mark.parametrize("shared", [True, False])
@pytest.mark.parametrize("retry", [True, False])
@pytest.mark.parametrize("sqlite", [False, True])
async def test_nested_workflow_attempt_costs(tmp_path, sqlite, use_async, stream, store_outputs, shared, retry):
    from agno.db.in_memory import InMemoryDb
    from agno.db.sqlite import SqliteDb
    from agno.workflow import Step, StepOutput, Workflow
    from agno.workflow.types import HumanReview, OnError

    db = SqliteDb(db_file=str(tmp_path / "attempts.db")) if sqlite else InMemoryDb()
    attempts = 0

    def publish(step_input):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("publish failed")
        return StepOutput(content="published")

    fail = HumanReview(on_error=OnError.fail)
    inner = Workflow(
        name="inner",
        db=db if shared else None,
        telemetry=False,
        store_executor_outputs=store_outputs,
        steps=[
            Step(name="draft", agent=Agent(model=model(answer(0.05), answer(0.03)), telemetry=False)),
            Step(name="publish", executor=publish, max_retries=0, human_review=fail),
        ],
    )
    workflow = Workflow(
        name="outer",
        db=db,
        telemetry=False,
        store_executor_outputs=store_outputs,
        steps=[
            Step(name="read", agent=Agent(model=model(answer(0.02)), telemetry=False)),
            Step(name="write", workflow=inner, max_retries=int(retry), human_review=fail),
        ],
    )
    if retry:
        run = await _run_workflow(workflow, use_async, stream)
    else:
        with pytest.raises(RuntimeError, match="publish failed"):
            await _run_workflow(workflow, use_async, stream)
        run = workflow.get_run("r", session_id="s")
    assert attempts == (2 if retry else 1)
    _check_workflow_cost(workflow, run, 0.10 if retry else 0.07, 3 if retry else 2)


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [True, False])
@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("store_outputs", [True, False])
@pytest.mark.parametrize("decision", ["skip", "retry", "cancel", "approve"])
@pytest.mark.parametrize("sqlite", [False, True])
async def test_output_review_costs(tmp_path, sqlite, use_async, stream, store_outputs, decision):
    from agno.db.in_memory import InMemoryDb
    from agno.db.sqlite import SqliteDb
    from agno.workflow import Step, Workflow
    from agno.workflow.types import HumanReview, OnReject

    review = HumanReview(
        requires_output_review=True, on_reject=OnReject.cancel if decision == "approve" else OnReject(decision)
    )
    workflow = Workflow(
        name="review",
        db=SqliteDb(db_file=str(tmp_path / "review.db")) if sqlite else InMemoryDb(),
        telemetry=False,
        store_executor_outputs=store_outputs,
        steps=[
            Step(
                name="draft", agent=Agent(model=model(answer(0.05), answer(0.03)), telemetry=False), human_review=review
            ),
            Step(name="check", agent=Agent(model=model(answer(0.02)), telemetry=False)),
        ],
    )
    paused = await _run_workflow(workflow, use_async, stream)
    _check_workflow_cost(workflow, paused, 0.05, 1)
    requirement = paused.steps_requiring_output_review[0]
    if decision == "approve":
        requirement.confirm()
    else:
        requirement.reject()
    run = await _run_workflow(workflow, use_async, stream, paused)
    if decision == "retry":
        _check_workflow_cost(workflow, run, 0.08, 2)
        run.steps_requiring_output_review[0].confirm()
        run = await _run_workflow(workflow, use_async, stream, run)
    if decision == "cancel":
        _check_workflow_cost(workflow, run, 0.05, 1)
    elif decision == "retry":
        _check_workflow_cost(workflow, run, 0.10, 3)
    else:
        _check_workflow_cost(workflow, run, 0.07, 2)


@pytest.mark.asyncio
@pytest.mark.parametrize("sqlite", [False, True])
@pytest.mark.parametrize("store_outputs", [False, True])
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("stream", [False, True])
async def test_group_failure_keeps_completed_charges(tmp_path, sqlite, store_outputs, use_async, stream):
    from agno.db.in_memory import InMemoryDb
    from agno.db.sqlite import SqliteDb
    from agno.workflow import Step, Steps, Workflow

    db = SqliteDb(db_file=str(tmp_path / "group.db")) if sqlite else InMemoryDb()
    group = Steps(
        name="prepare",
        steps=[
            Step(name="read", agent=Agent(model=model(answer(0.05)), telemetry=False)),
            _failing_step(),
        ],
    )
    workflow = Workflow(
        name="job",
        db=db,
        telemetry=False,
        store_executor_outputs=store_outputs,
        steps=[group, Step(name="check", agent=Agent(model=model(answer(0.02)), telemetry=False))],
    )
    run = await _run_workflow(workflow, use_async, stream)
    assert not run.step_results[0].success and run.step_results[1].success
    _check_workflow_cost(workflow, run, 0.07, 2)


@pytest.mark.asyncio
@pytest.mark.parametrize("sqlite", [False, True])
@pytest.mark.parametrize("as_team", [False, True])
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("container", ["steps", "condition", "router", "loop"])
async def test_group_confirmation_keeps_completed_charges(tmp_path, sqlite, as_team, use_async, stream, container):
    from agno.db.in_memory import InMemoryDb
    from agno.db.sqlite import SqliteDb
    from agno.team import Team
    from agno.tools import tool
    from agno.workflow import Condition, Loop, Router, Step, StepOutput, Steps, Workflow

    db = SqliteDb(db_file=str(tmp_path / "confirm.db")) if sqlite else InMemoryDb()
    reader = Agent(model=model(answer(0.02)), telemetry=False)

    def read(step_input):
        result = reader.run("read")
        return StepOutput(content=result.content, metrics=result.metrics)

    @tool(requires_confirmation=True)
    def wait() -> str:
        """Wait for approval."""
        return "done"

    call = _tool_call(MessageMetrics(input_tokens=10, output_tokens=2, total_tokens=12, cost=0.05))
    opts = dict(name="Reviewer", model=model(call, answer(0.03)), tools=[wait], db=db, telemetry=False)
    review = Step(name="review", team=Team(members=[], **opts)) if as_team else Step(name="review", agent=Agent(**opts))
    children = [Step(name="read", executor=read), review]
    if container == "loop":
        group = Loop(name="prepare", steps=children, max_iterations=1)
    elif container == "condition":
        group = Condition(name="prepare", evaluator=lambda step_input: True, steps=children)
    elif container == "router":
        group = Router(name="prepare", selector=lambda step_input: children, choices=children)
    else:
        group = Steps(name="prepare", steps=children)
    workflow = Workflow(name="job", db=db, telemetry=False, steps=[group])
    if stream:
        paused = await _run_workflow(workflow, use_async, stream)
    elif use_async:
        paused = await workflow.arun("hi", session_id="s", run_id="r")
    else:
        paused = workflow.run("hi", session_id="s", run_id="r")
    assert paused.is_paused
    assert paused.metrics.steps["read"].metrics.cost == pytest.approx(0.02)
    req = paused.step_requirements[-1].executor_requirements[0]
    req["confirmation"] = True
    req["tool_execution"]["confirmed"] = True
    run = await _run_workflow(workflow, use_async, stream, paused)
    assert not run.is_paused
    _check_workflow_cost(workflow, run, 0.10, 3)


@pytest.mark.asyncio
@pytest.mark.parametrize("sqlite", [False, True])
@pytest.mark.parametrize("store_outputs", [False, True])
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("stream", [False, True])
async def test_loop_failure_keeps_prior_and_current_iteration_costs(tmp_path, sqlite, store_outputs, use_async, stream):
    from agno.db.in_memory import InMemoryDb
    from agno.db.sqlite import SqliteDb
    from agno.run.base import RunStatus
    from agno.workflow import Loop, Step, StepOutput, Workflow

    db = SqliteDb(db_file=str(tmp_path / "loop.db")) if sqlite else InMemoryDb()
    attempts = 0

    def save(step_input):
        nonlocal attempts
        attempts += 1
        if attempts > 1:
            raise ConnectionError("storage offline")
        return StepOutput(content="saved")

    reader = Agent(model=model(answer(0.05), answer(0.05)), telemetry=False)
    loop = Loop(
        name="prepare",
        max_iterations=3,
        steps=[Step(name="read", agent=reader), Step(name="save", executor=save, max_retries=1)],
    )
    workflow = Workflow(name="job", db=db, telemetry=False, store_executor_outputs=store_outputs, steps=[loop])
    with pytest.raises(ConnectionError, match="storage offline"):
        await _run_workflow(workflow, use_async, stream)
    run = workflow.get_run("r", session_id="s")
    assert run.status == RunStatus.error and attempts == 3
    _check_workflow_cost(workflow, run, 0.10, 2)


def test_failed_group_retains_unpriced_usage():
    from agno.db.in_memory import InMemoryDb
    from agno.workflow import Step, Steps, Workflow

    reader = model(answer())
    reader.id = "private-reader"
    group = Steps(
        name="prepare",
        steps=[
            Step(name="read", agent=Agent(model=reader, telemetry=False)),
            _failing_step(),
        ],
    )
    workflow = Workflow(
        name="job",
        db=InMemoryDb(),
        telemetry=False,
        store_executor_outputs=False,
        steps=[group, Step(name="check", agent=Agent(model=model(answer(0.02)), telemetry=False))],
    )
    run = workflow.run("hi", session_id="s")
    for metrics in (run.metrics.totals, workflow.get_session_metrics("s")):
        assert metrics.cost == pytest.approx(0.02)
        assert metrics.priced_calls == metrics.unpriced_calls == 1
    daily = workflow.db.calculate_metrics()[0]["token_metrics"]
    assert daily["priced_calls"] == daily["unpriced_calls"] == 1 and daily["total_tokens"] == 24
