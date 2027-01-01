import json
from dataclasses import replace
from datetime import datetime, timezone

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import select

from agno.db.span_storage import ToolResultIndex, trace_inputs
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.tracing import DatabaseSpanExporter
from agno.tracing.schemas import Span, create_trace_from_spans

KIND = "openinference.span.kind"
FLAT = "llm.input_messages.0.message.content"
OUTPUT = 'café "quoted"\n' * 300
TOOL = {KIND: "TOOL", "output.value": OUTPUT}
LLM = {
    KIND: "LLM",
    "input.value": json.dumps({"messages": [{"role": "tool", "content": OUTPUT}]}, ensure_ascii=False),
    FLAT: OUTPUT,
}


def span(span_id, attrs, parent=None):
    now = datetime.now(timezone.utc)
    return Span(span_id, "trace", parent, span_id, "INTERNAL", "OK", None, now, now, 0, attrs.copy(), now)


@pytest.mark.parametrize("enabled", [False, True])
def test_exporter_preserves_other_processors_and_single_reads(tmp_path, enabled):
    path = str(tmp_path / "trace.db")
    db = SqliteDb(db_file=path)
    provider = TracerProvider()
    external = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(DatabaseSpanExporter(db, compact_tool_results=enabled)))
    provider.add_span_processor(SimpleSpanProcessor(external))
    tracer = provider.get_tracer("test")
    with tracer.start_as_current_span("root"):
        with tracer.start_as_current_span("tool", attributes=TOOL):
            pass
        with tracer.start_as_current_span("model", attributes=LLM) as model:
            model_id = format(model.get_span_context().span_id, "016x")
    provider.shutdown()
    assert dict(external.get_finished_spans()[1].attributes) == LLM
    table = db._get_table(table_type="spans")
    with db.Session() as session:
        raw = session.scalar(select(table.c.attributes).where(table.c.span_id == model_id))
    assert (FLAT not in raw) == enabled
    assert ("quoted" not in raw["input.value"]) == enabled
    reader = SqliteDb(db_file=path)
    assert reader.get_span(model_id).attributes == LLM
    assert next(s for s in reader.get_spans() if s.span_id == model_id).attributes == LLM


@pytest.mark.asyncio
async def test_async_batch_and_filtered_reads(tmp_path):
    db = AsyncSqliteDb(db_file=str(tmp_path / "trace.db"))
    tool = span("tool", TOOL)
    model = span("model", LLM, "parent")
    await db.upsert_trace(create_trace_from_spans([tool]))
    await db.create_spans([model, tool], _index=ToolResultIndex())
    table = await db._get_table(table_type="spans")
    async with db.async_session_factory() as session:
        raw = await session.scalar(select(table.c.attributes).where(table.c.span_id == "model"))
    assert FLAT not in raw
    assert (await db.get_span("model")).attributes == LLM
    assert (await db.get_spans(parent_span_id="parent"))[0].attributes == LLM
    assert model.attributes == LLM
    assert await trace_inputs(db, ["trace"]) == {"trace": None}


def test_only_exact_same_trace_matches_and_preserve_redaction(tmp_path):
    index = ToolResultIndex()
    tool = span("tool", TOOL)
    model = span("model", LLM)
    changed = LLM["input.value"].replace("quoted", "changed")
    for candidate in [
        replace(model, trace_id="other"),
        span("edited", {**LLM, "input.value": changed}),
        span("invalid", {**LLM, "input.value": OUTPUT}),
        span("formatted", {**LLM, "input.value": LLM["input.value"] + " "}),
        span("user", {**LLM, "input.value": LLM["input.value"].replace('"tool"', '"user"')}),
    ]:
        stored, _ = index.prepare([tool, candidate])
        assert stored[1] == candidate

    db = SqliteDb(db_file=str(tmp_path / "trace.db"))
    redacted = span("redacted", {**LLM, FLAT: "[REDACTED]"})
    hidden = span("hidden", {KIND: "LLM", "input.value": LLM["input.value"]})
    db.upsert_trace(create_trace_from_spans([tool]))
    db.create_spans([tool, redacted, hidden], _index=index)
    assert db.get_span("redacted").attributes == redacted.attributes
    assert db.get_span("hidden").attributes == hidden.attributes


def test_rollback_does_not_publish_references(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "trace.db"))
    index = ToolResultIndex()
    tool = span("duplicate", TOOL)
    db.upsert_trace(create_trace_from_spans([tool]))
    db.create_spans([tool, tool], _index=index)
    assert db.get_span("duplicate") is None
    db.create_spans([span("model", LLM)], _index=index)
    assert db.get_span("model").attributes == LLM


def test_missing_tool_does_not_resolve_from_another_trace(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "trace.db"))
    tool = span("tool", TOOL)
    model = span("model", LLM)
    other = replace(tool, trace_id="unrelated")
    db.upsert_trace(create_trace_from_spans([model]))
    db.upsert_trace(create_trace_from_spans([other]))
    # Simulate an imported partial trace with a stale reference.
    stored, _ = ToolResultIndex().prepare([tool, model])
    db.create_spans([other, stored[1]])
    restored = db.get_span("model")
    assert FLAT not in restored.attributes
    assert json.loads(restored.attributes["input.value"])["messages"][0]["content"] is None


def check_document_store(db, compact=True):
    tool = span("tool", TOOL)
    model = span("model", LLM, "parent")
    exporter = DatabaseSpanExporter(db)
    exporter._export_sync({"trace": [tool, model]})
    if compact:
        assert [r["span_id"] for r in db._span_rows(["trace"], roots=True)] == ["tool"]
    raw = db._get_raw_span("model")
    assert (FLAT not in raw.attributes) == compact
    assert db.get_span("model").attributes == LLM
    assert db.get_spans(parent_span_id="parent")[0].attributes == LLM
    assert next(s for s in db.get_spans(trace_id="trace") if s.span_id == "model").attributes == LLM


def test_json_default_and_failed_source(tmp_path, monkeypatch):
    from agno.db.json import JsonDb

    check_document_store(JsonDb(db_path=str(tmp_path / "complete")))
    db = JsonDb(db_path=str(tmp_path / "partial"))
    create = db._insert_span_batch
    monkeypatch.setattr(db, "_insert_span_batch", lambda batch: False if batch[0].span_id == "tool" else create(batch))
    check_document_store(db, compact=False)


@pytest.mark.parametrize("expire", [None, 60])
def test_redis_keeps_independently_expiring_spans_self_contained(expire, monkeypatch):
    fakeredis = pytest.importorskip("fakeredis")
    from redis import ConnectionPool, Redis

    from agno.db.redis import RedisDb

    pool = ConnectionPool(
        connection_class=getattr(fakeredis, "FakeRedisConnection", None) or fakeredis.FakeConnection,
        server=fakeredis.FakeServer(),
        decode_responses=True,
    )
    db = RedisDb(redis_client=Redis(connection_pool=pool), expire=expire)
    monkeypatch.setattr(db, "_get_all_records", lambda table: pytest.fail("unfiltered scan"))
    check_document_store(db, compact=expire is None)


def test_dynamo_default():
    moto = pytest.importorskip("moto")
    boto3 = pytest.importorskip("boto3")
    from agno.db.dynamo import DynamoDb

    with moto.mock_aws():
        check_document_store(DynamoDb(db_client=boto3.client("dynamodb", region_name="us-east-1")))


@pytest.mark.asyncio
async def test_async_mongo_default(monkeypatch):
    from unittest.mock import AsyncMock, Mock

    pytest.importorskip("pymongo")
    from agno.db.mongo import AsyncMongoDb

    db = AsyncMongoDb(db_url="mongodb://localhost:27017", db_name="test")
    documents = {}
    collection = Mock()

    async def insert(rows):
        documents.update({r["span_id"]: r for r in rows})
        return Mock(acknowledged=True)

    collection.insert_many = insert
    collection.find.return_value.to_list = AsyncMock(side_effect=lambda **kwargs: [documents["tool"]])
    collection.find_one = AsyncMock(side_effect=lambda query: json.loads(json.dumps(documents[query["span_id"]])))
    monkeypatch.setattr(db, "_get_collection", AsyncMock(return_value=collection))
    monkeypatch.setattr(db, "upsert_trace", AsyncMock())
    exporter = DatabaseSpanExporter(db)
    await exporter._do_async_export({"trace": [span("tool", TOOL)]})
    await exporter._do_async_export({"trace": [span("model", LLM)]})
    assert FLAT not in documents["model"]["attributes"]
    collection.find_one.assert_not_called()
    assert (await db.get_span("model")).attributes == LLM
    collection.find.return_value.limit.return_value.to_list = AsyncMock(return_value=[documents["model"]])
    assert (await db.get_spans(trace_id="trace"))[0].attributes == LLM


@pytest.mark.asyncio
async def test_trace_list_reads_only_roots(tmp_path, monkeypatch):
    from sqlalchemy import event

    db = SqliteDb(db_file=str(tmp_path / "trace.db"))
    exporter = DatabaseSpanExporter(db)
    for name in ("a", "b"):
        rows = [
            span("agent", {KIND: "AGENT", "input.value": name}),
            span("tool", TOOL, "agent"),
            span("model", LLM, "agent"),
        ]
        exporter._export_sync({name: [replace(s, trace_id=name, span_id=name + s.span_id) for s in rows]})
    queries = []
    event.listen(
        db.db_engine, "before_cursor_execute", lambda conn, cursor, statement, *args: queries.append(statement)
    )
    monkeypatch.setattr(db, "get_spans", lambda **kw: pytest.fail("full trace fetched"))
    assert await trace_inputs(db, ["a", "b"]) == {"a": "a", "b": "b"}
    assert len(queries) == 1
    assert "parent_span_id IS NULL" in queries[0]


def test_incremental_prefix_and_bulk_lookup(tmp_path, monkeypatch):
    from unittest.mock import Mock

    from agno.db import span_storage
    from agno.db.json import JsonDb

    db = JsonDb(db_path=str(tmp_path))
    exporter = DatabaseSpanExporter(db)
    outputs = [str(i) + OUTPUT for i in range(5)]
    messages = []
    attrs = {KIND: "LLM"}
    lookup = Mock(wraps=db._span_rows)
    monkeypatch.setattr(db, "_span_rows", lookup)
    digest = Mock(wraps=span_storage.sha256)
    monkeypatch.setattr(span_storage, "sha256", digest)
    for i, output in enumerate(outputs):
        messages.append({"role": "tool", "content": output})
        attrs[f"llm.input_messages.{i}.message.content"] = output
        attrs["input.value"] = json.dumps({"messages": messages})
        if i:
            attrs[FLAT] = "[REDACTED]"
        exporter._export_sync({"trace": [span(f"tool{i}", {**TOOL, "output.value": output}, "root")]})
        exporter._export_sync({"trace": [span(f"model{i}", attrs, "root")]})
    assert digest.call_count == 2 * len(outputs)
    lookup.assert_not_called()
    assert db.get_span("model4").attributes == attrs
    lookup.assert_called_once()
    assert len(lookup.call_args.args[0]) == 5
    # Edited history must invalidate the prefix, even with unchanged message IDs.
    messages[0]["content"] = "changed"
    attrs["input.value"] = json.dumps({"messages": messages})
    exporter._export_sync({"trace": [span("edited", attrs, "root")]})
    assert db.get_span("edited").attributes == attrs
    exporter._export_sync({"trace": [span("root", {KIND: "AGENT"})]})
    assert not exporter._index._prefixes
