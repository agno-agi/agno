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


def test_responses_mixed_ttls():
    m = OpenAIResponses(id="gpt-6.1-terra")
    usage = m._get_metrics(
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
        )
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
        {"input_tokens": -1},
        {"input_tokens": 2, "cache_read_tokens": 3},
        {"output_tokens": 1, "reasoning_tokens": 2},
        {"input_tokens": 2, "audio_input_tokens": 1},
        {"input_tokens": 10, "cache_write_tokens": 1, "provider_metrics": {"long_cache_write_tokens": 3}},
    ],
)
def test_insufficient_or_inconsistent_information(kwargs):
    usage = priced(**kwargs)
    assert usage.cost is None and usage.cost_subtotal is None and usage.unpriced_calls == 1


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
    assert run.details["model"][0].cost is None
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
        assert item.cost is None and item.cost_subtotal == pytest.approx(0.00002)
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
    assert run.metrics.details["tool_model"][0].cost == pytest.approx(0.07)


@pytest.mark.parametrize("stream", [True, False])
def test_missing_second_usage_and_history(stream):
    from tests.unit.models.test_model_call_metrics import wait

    agent = Agent(
        model=model(_tool_call(MessageMetrics(cost=0.2)), ModelResponse(role="assistant", content="ok")),
        tools=[wait],
        telemetry=False,
    )
    result = list(agent.run("hi", stream=True, yield_run_output=True))[-1] if stream else agent.run("hi")
    assert result.metrics.cost is None and result.metrics.cost_subtotal == 0.2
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
    assert usage["judge_cost"] is None and usage["total_cost"] is None and run.cost is None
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
    assert usage["cost_coverage"]["total"]["cost_subtotal"] == 0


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
        OpenAIResponses(id="gpt-6.1-terra")._get_metrics(
            NS(
                input_tokens=10,
                output_tokens=10,
                total_tokens=20,
                input_tokens_details=None,
                output_tokens_details=None,
            )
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
    assert case.usage["total_cost"] is None and case.metrics.cost is None
    assert case.metrics.cost_subtotal == 0.01
    assert result.spend["total_cost"]["unpriced_calls"] == 1
