import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agno.eval import SearchCase, SearchEval
from agno.eval.metrics import MRR, ErrorRate, HitRate, Latency, Metric, Precision, Recall
from agno.knowledge.document import Document
from agno.tools.function import ToolResult


def test_release_calculations():
    # Alternatives count once. Rank seven is a near miss. Failures remain in the denominator.
    def search(query):
        if query == "error":
            raise RuntimeError("private")
        hits = {"hit": ["a", "a", "b"], "near": list("abcdefg"), "miss": []}[query]
        return json.dumps({"results": [{"path": x} for x in hits]})

    cases = [
        SearchCase("hit", ["b", "c"], tags=["help"]),
        SearchCase("near", ["g"], tags=["help"]),
        SearchCase("miss", ["x"]),
        SearchCase("error", ["z"]),
    ]
    report = SearchEval(
        search=search,
        match_on="path",
        cases=cases,
        metrics=[
            HitRate(5, 0.78),
            HitRate(10, 0.835),
            MRR(10, 0.54),
            Latency(95, 1000),
            ErrorRate(0),
            Recall(5),
            Precision(5),
        ],
    ).run()
    assert [r.first_rank for r in report.results] == [2, 7, None, None]
    assert [m.value for m in report.measurements] == [
        0.25,
        0.5,
        (0.5 + 1 / 7) / 4,
        max(r.latency_ms for r in report.results[:3]),
        0.25,
        0.125,
        0.05,
    ]
    assert report.by_tag["help"][0].value == 0.5
    assert report.measurements[-1].passed is None
    assert report.error_count == 1 and report.status == "FAIL" and len(report.failures) == 4
    assert report.results[1] in report.misses(5) and report.results[1] not in report.misses(10)
    assert json.loads(json.dumps(report.to_dict()))["misses"]["5"] == ["near", "miss", "error"]
    assert Latency(50).aggregate([9, 3, 7, 6]) == 6.5
    assert Latency(95).aggregate(list(range(1, 21))) == 19


def test_search_outage_cannot_pass_without_thresholds():
    def offline(query):
        raise ConnectionError()

    ev = SearchEval(search=offline, cases=[SearchCase("question", "page")])
    report = ev.run().to_dict()
    assert report["status"] == "ERROR"
    assert report["error_count"] == 1
    assert report["failures"] == []
    assert ev.run(limit=1).would_pass is False


@pytest.mark.asyncio
async def test_empty_control_cannot_mask_outage_and_valid_misses_count_as_success():
    async def search(query):
        if query == "offline":
            raise ConnectionError()
        return []

    cases = [SearchCase("offline", "a"), SearchCase("control", "b", expect_empty=True)]
    outage = await SearchEval(search=search, cases=cases, metrics=[HitRate(1)]).arun()
    assert outage.status == "ERROR" and outage.would_pass is False

    cases.append(SearchCase("miss", "c"))
    partial = await SearchEval(search=search, cases=cases, metrics=[ErrorRate(0.5)]).arun()
    assert partial.status == "PASS" and partial.would_pass is True


def test_shapes_and_metrics():
    class Count(Metric):
        def score(self, row):
            return len(row.ranked)

    case = SearchCase("q", ["a", "b", "c"])
    result = SearchEval(
        cases=[case],
        search=lambda q: ToolResult(content="", structured_content={"results": [{"id": "a"}]}),
        metrics=[HitRate(3), Recall(3), Count()],
    ).run()
    assert result.results[0].scores == [1, 1 / 3, 1]
    for match in ("sku", lambda item: item.sku):
        row = (
            SearchEval(
                cases=[case],
                search=lambda q: {"hits": [SimpleNamespace(sku="a")] * 2},
                result_adapter=lambda raw: raw["hits"],
                match_on=match,
                deduplicate=False,
            )
            .run()
            .results[0]
        )
        assert row.ranked == ["a", "a"]
    result = SearchEval(
        cases=[{"query": "q", "expected": ["a"]}],
        knowledge=SimpleNamespace(search=lambda q: [Document(content="test", content_id="a", id="chunk")]),
    ).run()
    assert result.results[0].ranked == ["a"]


@pytest.mark.parametrize(
    "raw",
    [
        [{}],
        [{"id": None}],
        {"results": [], "error": "failed"},
        "oops",
        {},
        None,
        ToolResult(content="[]", is_error=True),
    ],
)
def test_malformed(raw):
    row = SearchEval(search=lambda q: raw, cases=[SearchCase("q", [1])]).run().results[0]
    assert row.error and row.scores == [0, 0, None, 1]


@pytest.mark.parametrize(
    "factory",
    [
        lambda: HitRate(0),
        lambda: MRR(1, 1.1),
        lambda: ErrorRate(-1),
        lambda: Latency(0),
        lambda: Latency(101),
        lambda: Latency(99, -1),
        lambda: SearchCase("q", []),
        lambda: SearchCase("q", [None]),
        lambda: SearchCase("", ["x"]),
        lambda: SearchEval(search=str, cases=[]),
        lambda: SearchEval(search=str, knowledge=object(), cases=[SearchCase("q", [1])]),
        lambda: SearchEval(search=str, cases=[SearchCase("q", [1]), SearchCase(" Q ", [2])]),
    ],
)
def test_invalid(factory):
    with pytest.raises(ValueError):
        factory()


@pytest.mark.asyncio
async def test_parallel_sample_timeout_and_cancellation():
    running = peak = 0

    async def search(q):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        try:
            await asyncio.sleep(10 if q == "3" else 0)
            return []
        finally:
            running -= 1

    ev = SearchEval(
        cases=[SearchCase(str(i), [i]) for i in range(4)],
        search=search,
        workers=2,
        timeout=0.05,
        metrics=[HitRate(5, 1)],
    )
    result = await ev.arun()
    assert [r.query for r in result.results] == list("0123")
    assert result.error_count == 1 and "Timeout" in result.results[-1].error
    assert peak == 2 and running == 0
    sample = await ev.arun(limit=2)
    assert sample.status == "PASS" and not sample.failures
    task = asyncio.create_task(ev.arun())
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert running == 0


def test_corpus():
    source = SimpleNamespace(
        page_store=object(),
        asetup=AsyncMock(),
        filesystem=SimpleNamespace(
            aget_corpus=AsyncMock(
                return_value=SimpleNamespace(stamp="snapshot", pages={"/a.md": SimpleNamespace(revision="v1")})
            )
        ),
        aread_full_page=AsyncMock(return_value="# A\n\nUseful content."),
        asearch=AsyncMock(return_value=[Document(content="test", meta_data={"path": "/a.md"})]),
    )
    ev = SearchEval(knowledge=source, corpus=source, cases=[SearchCase("q", ["/a/"])], max_corpus_chars=100)
    result = ev.run()
    assert result.corpus_revision == "snapshot" and result.results[0].first_rank == 1
    source.aread_full_page.assert_awaited_once_with("/a.md", revision="v1", max_chars=100)
    source.aread_full_page.return_value = None
    with pytest.raises(ValueError, match="limit"):
        ev.run()
    source.aread_full_page.return_value = "# A"
    with pytest.raises(ValueError, match="no retrievable"):
        ev.run()
    for state, reason in [(None, "missing"), (True, "gained content")]:
        with pytest.raises(ValueError, match=reason):
            SearchEval(
                search=str,
                cases=[SearchCase("q", [1]), SearchCase("stub", [2], expect_empty=True)],
                corpus=lambda key: True if key == 1 else state,
            ).run()


@pytest.mark.parametrize("source_type", ["plain", "toolkit", "async_hooks"])
def test_timeout_excludes_waiting_for_a_busy_thread(source_type):
    import time

    from agno.tools import Toolkit, tool

    completed = []

    async def before():
        await asyncio.sleep(0)

    async def after(fc):
        completed.append(fc.result)

    busy = False

    def search(query):
        nonlocal busy
        assert not busy
        if query == "slow":
            busy = True
            time.sleep(0.25)
            busy = False
        return [{"id": query}]

    cases = [SearchCase(q, [q]) for q in ("slow", "a", "b", "c")]
    source = search
    if source_type == "toolkit":
        source = Toolkit(tools=[search])
    elif source_type == "async_hooks":
        source = tool(pre_hook=before, post_hook=after)(search)
    rows = SearchEval(search=source, cases=cases, workers=1, timeout=0.05).run().results
    assert "Timeout" in rows[0].error
    assert [row.first_rank for row in rows] == [None, 1, 1, 1]
    if source_type == "async_hooks":
        assert completed == [[{"id": case.query}] for case in cases]


@pytest.mark.parametrize("status", ["failed", "processing", "partial", "completed", None])
def test_corpus_ingestion_state(status):
    from agno.knowledge.content import Content, ContentStatus

    content = Content(size=123, status=ContentStatus(status) if status else None)
    corpus = SimpleNamespace(aget_content_by_id=AsyncMock(return_value=content))
    ev = SearchEval(cases=[SearchCase("q", ["doc"])], search=lambda q: [], corpus=corpus)
    if status in ("failed", "processing"):
        with pytest.raises(ValueError, match="invalid corpus"):
            ev.run()
    else:
        assert ev.run().error_count == 0


@pytest.mark.parametrize(
    "options, expected",
    [
        ({}, None),
        ({"name": "Docs / API"}, None),
        ({"name": "Agno Docs"}, "agno-docs"),
        ({"name": "Docs / API", "id": "manual"}, "manual"),
    ],
)
def test_search_eval_reports_collection_id_only_when_available(options, expected):
    from unittest.mock import MagicMock

    from agno.knowledge import Knowledge
    from agno.vectordb.base import VectorDb

    db = MagicMock(spec=VectorDb)
    db.embedder = SimpleNamespace(id="embed")
    db.async_search = AsyncMock(return_value=[Document(id="doc", content="text")])
    knowledge = Knowledge(vector_db=db, **options)
    result = SearchEval(knowledge=knowledge, cases=[SearchCase("q", ["doc"])]).run()
    assert result.results[0].ranked == ["doc"]
    assert result.configuration["embedding_model"] == "embed"
    if expected is None:
        assert "knowledge_id" not in result.configuration
    else:
        assert result.configuration["knowledge_id"] == expected


@pytest.mark.asyncio
async def test_knowledge_failures_only_propagate_during_evaluation():
    from unittest.mock import MagicMock

    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.base import VectorDb

    db = MagicMock(spec=VectorDb)
    db.async_search = AsyncMock(side_effect=ConnectionError("offline"))
    db.search.side_effect = ConnectionError("offline")
    knowledge = Knowledge(vector_db=db)
    for source in ({"knowledge": knowledge}, {"search": knowledge.search}):
        ev = SearchEval(cases=[SearchCase("q", ["doc"])], metrics=[ErrorRate(0)], **source)
        result, ordinary = await asyncio.gather(ev.arun(), knowledge.asearch("q"))
        assert ordinary == [] and knowledge.search("q") == []
        assert result.status == "ERROR" and result.results[0].error == "ConnectionError"
    db.async_search = AsyncMock(return_value=[])
    assert (await SearchEval(knowledge=knowledge, cases=[SearchCase("q", ["doc"])]).arun()).error_count == 0


def test_error_envelopes_cannot_be_hidden_by_adapter_or_json():
    for raw, adapter in [
        ({"error": "offline", "hits": []}, lambda r: r["hits"]),
        ('{"tool_call_error": true, "results": []}', None),
    ]:
        ev = SearchEval(search=lambda q: raw, result_adapter=adapter, cases=[SearchCase("q", [1])])
        assert ev.run().error_count == 1


async def test_registered_search_once_per_case_with_structured_text_and_errors():
    from agno.tools import tool

    calls = []

    @tool
    async def lookup(*, query: str, limit: int = 2):
        calls.append(query)
        assert limit == 2
        if query == "failure":
            raise RuntimeError("private details")
        if query == "text":
            return ToolResult(content='{"results": [{"path": "/ok"}]}')
        return ToolResult(
            content='{"results": []}',
            structured_content={
                "results": [] if query == "empty" else [{"path": "/a"}, {"path": "/a"}, {"path": "/ok"}]
            },
            is_error=query == "error",
        )

    queries = ["structured", "text", "empty", "error", "failure"]
    ev = SearchEval(
        search=lookup,
        cases=[SearchCase(q, "/ok", tags=["valid" if q in queries[:2] else "other"]) for q in queries],
        match_on="path",
    )
    assert ev.search is lookup
    report = await ev.arun()
    assert sorted(calls) == sorted(queries)
    assert [r.first_rank for r in report.results] == [2, 1, None, None, None]
    assert report.error_count == 2 and report.results[2].error is None
    assert "private details" not in json.dumps(report.to_dict())
    assert report.measurements[0].value == 0.4
    calls.clear()
    sample = await ev.arun(tag="valid")
    assert sorted(calls) == ["structured", "text"]
    assert sample.status == "PASS" and sample.measurements[0].value == 1


def test_toolkit_selection_and_adapter():
    from agno.tools import Toolkit

    def lookup(query):
        pytest.fail("sync version used")

    async def alookup(query):
        return ToolResult(content=query)

    def other():
        pytest.fail("wrong tool")

    kit = Toolkit(tools=[lookup, other], async_tools=[(alookup, "lookup")])
    cases = [SearchCase("q", ["q"])]
    with pytest.raises(ValueError, match="Select"):
        SearchEval(search=kit, cases=cases)
    with pytest.raises(ValueError, match="missing"):
        SearchEval(search=kit, tool_name="missing", cases=cases)
    with pytest.raises(ValueError, match="Toolkit"):
        SearchEval(search=str, tool_name="lookup", cases=cases)
    ev = SearchEval(search=kit, tool_name="lookup", cases=cases, result_adapter=lambda data: [{"id": data.content}])
    assert ev.run().results[0].first_rank == 1

    def positional(text, /):
        return [{"id": text}]

    assert SearchEval(search=positional, cases=cases).run().results[0].first_rank == 1


async def test_registered_async_timeout_and_concurrency():
    from agno.tools import tool

    active = peak = 0

    @tool
    async def lookup(query: str):
        nonlocal active, peak
        active += 1
        peak = max(active, peak)
        try:
            await asyncio.sleep(10 if query == "slow" else 0)
            return []
        finally:
            active -= 1

    ev = SearchEval(search=lookup, cases=[SearchCase(q, [1]) for q in ("slow", "two", "three")], workers=2, timeout=0.1)
    report = await ev.arun()
    assert peak == 2 and active == 0 and report.error_count == 1
    assert "Timeout" in report.results[0].error


@pytest.mark.parametrize("args", [["--tag", "empty"], ["--limit", "1"]])
def test_empty_only_search_selection_rejected_before_setup(args):
    from agno.eval import cli

    cases = [SearchCase("stub", 1, tags=["empty"], expect_empty=True), SearchCase("hit", 2)]
    search = SearchEval(search=lambda q: [], cases=cases)
    setup = AsyncMock()
    assert cli([search], argv=[*args, "--list"], setup=setup) == 0
    assert cli([search], argv=args, setup=setup) == 2
    setup.assert_not_awaited()


def test_status_and_cli(tmp_path):
    from agno.eval import cli, run_evals

    cases = [SearchCase("q", 1, tags=["help"]), SearchCase("next", 2)]
    ev = SearchEval(search=lambda q: [], cases=cases, metrics=[HitRate(1, min_score=1)])
    assert run_evals([ev]).exit_code == 1
    setup = AsyncMock()
    metadata = AsyncMock(return_value={"test": "exp"})
    path = tmp_path / "report.json"

    def run(*args):
        return cli([ev], argv=[*args, "--json-output", str(path)], setup=setup, metadata=metadata)

    assert run("--list") == run("--help") == 0
    assert run("--workers", "0") == run("--suite", "other") == 2
    setup.assert_not_awaited()
    metadata.assert_not_awaited()
    assert run("--tag", "help", "--workers", "2") == run("--limit", "1") == 0
    assert setup.await_count == 2
    data = json.loads(path.read_text())
    assert data["status"] == "PASS" and data["evaluations"]["search"]["sampled"]
    ev.search = AsyncMock(side_effect=ConnectionError("private"))
    assert ev.run().status == "ERROR"
    assert run() == run("--tag", "help") == 2
    assert json.loads(path.read_text())["status"] == "ERROR"


def test_some_failed_searches():
    from agno.eval import run_evals

    def search(q):
        if q == "down":
            raise ConnectionError("private")
        return [{"id": 1}]

    cases = [SearchCase("q", 1), SearchCase("down", 1)]
    ev = SearchEval(search=search, cases=cases)
    assert ev.run().status == run_evals([ev]).status == "ERROR"
    # An ErrorRate limit decides instead.
    assert run_evals([SearchEval(search=search, cases=cases, metrics=[ErrorRate(0.5)])]).status == "PASS"
    assert run_evals([SearchEval(search=search, cases=cases, metrics=[ErrorRate(0)])]).status == "FAIL"


def test_hook_and_metric_errors_are_recorded_on_the_case():
    class Broken(Metric):
        def score(self, row):
            return 1 / len(row.ranked)

    def on_case_end(case, row):
        if case.query == "hook":
            raise RuntimeError("bad hook")

    cases = [SearchCase("hook", 1), SearchCase("empty", 1), SearchCase("ok", 1)]
    ev = SearchEval(search=lambda q: [] if q == "empty" else [{"id": 1}], cases=cases, metrics=[Broken(), ErrorRate()])
    report = ev.run(on_case_end=on_case_end)
    assert [r.error for r in report.results] == [
        "hook: on_case_end RuntimeError: bad hook",
        "metric: Broken ZeroDivisionError: division by zero",
        None,
    ]
    assert report.measurements[1].value == 2 / 3


def test_later_corpus_error_keeps_finished_evaluations(tmp_path):
    from agno.eval import cli

    first = SearchEval(id="first", search=lambda q: [{"id": 1}], cases=[SearchCase("q", 1)])
    second = SearchEval(id="second", search=lambda q: [], cases=[SearchCase("q", 1)], corpus=lambda key: None)
    path = tmp_path / "report.json"
    assert cli([first, second], argv=["--json-output", str(path)]) == 2
    data = json.loads(path.read_text())["evaluations"]
    assert data["first"]["status"] == "PASS"
    assert data["second"]["status"] == "ERROR" and "invalid corpus" in data["second"]["error"]


def test_same_query_under_two_names():
    cases = [SearchCase("q", 1, "first"), SearchCase("q", 2, "second")]
    assert SearchEval(search=lambda q: [{"id": 1}], cases=cases).run().total == 2
    with pytest.raises(ValueError, match="duplicate query"):
        SearchEval(search=lambda q: [], cases=[SearchCase("q", 1), SearchCase("Q ", 2)])


def test_case_name_cannot_match_an_unnamed_query():
    named, unnamed = SearchCase("foo", "a", name="bar"), SearchCase("bar", "b")
    with pytest.raises(ValueError, match="duplicate query: bar"):
        SearchEval(search=lambda q: [], cases=[named, unnamed])
    with pytest.raises(ValueError, match="duplicate search case name: 'bar'"):
        SearchEval(search=lambda q: [], cases=[unnamed, named])


def test_selection_of_every_case_keeps_thresholds():
    from agno.eval import run_evals

    ev = SearchEval(search=lambda q: [], cases=[SearchCase("q", 1, tags=["help"])], metrics=[HitRate(1, min_score=1)])
    for report in (ev.run(limit=10), ev.run(tag="help")):
        assert not report.sampled and report.status == "FAIL" and report.would_pass is False
    assert run_evals([ev], limit=10).exit_code == 1


def test_would_pass_follows_status():
    def search(query):
        if query == "offline":
            raise ConnectionError()
        return [{"id": 1}]

    report = SearchEval(search=search, cases=[SearchCase("q", 1), SearchCase("offline", 2)], metrics=[HitRate(1)]).run()
    assert report.status == "ERROR" and report.would_pass is False


def test_case_metadata_hides_secrets():
    metadata = {"api_key": "secret", "owner": "docs", "cache": "redis://:pw-1@host", "note": "db_password=pw-2"}
    report = SearchEval(search=lambda q: [{"id": 1}], cases=[SearchCase("q", 1, metadata=metadata)]).run()
    assert report.results[0].metadata["owner"] == "docs"
    saved = json.dumps(report.to_dict())
    assert "secret" not in saved and "pw-1" not in saved and "pw-2" not in saved


def test_shared_validation_snapshot_and_metadata():
    from agno.eval import run_evals

    catalog = SimpleNamespace(stamp="v1", pages={"/a.md": SimpleNamespace(revision="r1")})
    load = AsyncMock(side_effect=[catalog, SimpleNamespace(stamp="v2", pages=catalog.pages)])
    docs = SimpleNamespace(
        id="docs",
        page_store=object(),
        asetup=AsyncMock(),
        filesystem=SimpleNamespace(aget_corpus=load),
        aread_full_page=AsyncMock(return_value="# Title\n\nUseful text"),
        asearch=AsyncMock(return_value=[]),
        vector_db=SimpleNamespace(embedder=SimpleNamespace(id="embed", api_key="private")),
    )
    cases = [SearchCase("where", ["/a"])]
    local = SearchEval(knowledge=docs, corpus=docs, cases=cases)
    external = SearchEval(id="external", search=lambda q: [], match_on="path", cases=cases, corpus=docs)
    report = run_evals(
        [local, external],
        metadata={
            "corpus_revision": "label",
            "max_tokens": 512,
        },
    )
    docs.asetup.assert_awaited_once()
    load.assert_awaited_once()
    data = report.to_dict()
    assert "private" not in json.dumps(data) and report.metadata == {"corpus_revision": "label", "max_tokens": 512}
    assert all(cfg["corpus_revision"] == "v1" for cfg in report.configuration.values())
    assert report.results["search"].configuration["embedding_model"] == "embed"
    cfg = report.results["external"].configuration
    assert cfg["search_backend"] == "callable" and "embedding_model" not in cfg
    assert cfg["validation_corpus"] == {"knowledge_id": "docs", "embedding_model": "embed"}
    assert external.run().corpus_revision == "v2"


def test_callable_function_subclass_keeps_positional_dispatch():
    from agno.tools import Function

    class Search(Function):
        def __call__(self, text, /):
            return [{"id": text}]

    source = Search(name="lookup", entrypoint=lambda query: pytest.fail("use the existing callable"))
    result = SearchEval(search=source, cases=[SearchCase("q", ["q"])]).run()
    assert result.results[0].first_rank == 1


async def test_timeout_during_async_pre_hook_never_starts_sync_search():
    from agno.tools import tool

    calls = []

    async def before(fc):
        if fc.arguments["query"] == "slow":
            await asyncio.sleep(1)

    @tool(pre_hook=before)
    def lookup(query):
        calls.append(query)
        return [{"id": query}]

    cases = [SearchCase(q, [q]) for q in ("slow", "fast")]
    result = await SearchEval(search=lookup, cases=cases, workers=1, timeout=0.1).arun()
    assert "Timeout" in result.results[0].error
    assert result.results[1].first_rank == 1
    assert calls == ["fast"]


@pytest.mark.parametrize("key", ["long-id", 0, 42])
def test_single_identifier(key):
    cases = [
        SearchCase("one", key),
        SearchCase("two", [key]),
        SearchCase("three", (key,)),
        {"query": "four", "expected": key},
    ]
    report = SearchEval(
        cases=cases, search=lambda q: [{"id": "other"}, {"id": key}], metrics=[HitRate(2), MRR(2)]
    ).run()
    assert all(row.expected == (key,) and row.scores == [1, 0.5] for row in report.results)


@pytest.mark.parametrize("key", ["", " ", (), False, 1.2, None, {}, ["ok", " "]])
def test_invalid_identifier(key):
    with pytest.raises(ValueError, match="identifier"):
        SearchCase("q", key)


def test_tag_intersection_before_sampling():
    cases = [
        SearchCase("a", 1),
        SearchCase("b", 1, "second", tags=["help", "fast", "help"]),
        SearchCase("c", 2, tags=["help"]),
    ]
    ev = SearchEval(cases=cases, search=lambda q: [], metrics=[HitRate(1, 1)])
    assert ev.select(tag="fast", name="second", limit=1) == (cases[1],)
    assert ev.select(tag="help", name="absent") == ()
    with pytest.raises(ValueError, match="no retrievable"):
        ev.run(tag="unknown")
    for report in (ev.run(tag="help"), asyncio.run(ev.arun(tag="help"))):
        assert report.status == "PASS" and not report.failures and report.would_pass is None
        assert report.measurements[0].passed is None and list(report.by_tag) == ["help", "fast"]
        assert report.configuration["tag"] == "help"
        assert [r.query for r in report.results] == ["b", "c"]
    full = ev.run()
    assert full.total == 3 and full.by_tag["help"][0].count == 2 and full.by_tag["fast"][0].count == 1
    assert not SearchEval(cases=cases[1:], search=lambda q: []).run(tag="help").sampled
    assert Latency(50).aggregate([1, 2]) == 1.5
    assert Latency(95).aggregate(list(range(1, 21))) == 19


@pytest.mark.parametrize("tags", ["help", [""], [" "], [None], ["bad "]])
def test_invalid_tags(tags):
    with pytest.raises((TypeError, ValueError), match="tags"):
        SearchCase("a", 1, tags=tags)


@pytest.mark.parametrize("value", ["false", "true", 0, 1, None])
def test_search_flags_require_booleans(value):
    with pytest.raises(ValueError, match="expect_empty"):
        SearchCase("q", 1, expect_empty=value)
    with pytest.raises(ValueError, match="deduplicate"):
        SearchEval(search=str, cases=[SearchCase("q", 1)], deduplicate=value)


@pytest.mark.parametrize(
    "raw",
    [
        '{"error":"offline","hits":[{"id":"a"}]}',
        ToolResult(content="", structured_content={"errors": ["offline"], "hits": [{"id": "a"}]}),
        ToolResult(content='{"tool_call_error":true,"hits":[{"id":"a"}]}'),
    ],
)
def test_adapter_cannot_discard_encoded_errors(raw):
    def adapt(value):
        pytest.fail("failed payload reached the adapter")

    report = SearchEval(search=lambda q: raw, cases=[SearchCase("q", "a")], result_adapter=adapt).run()
    assert report.error_count == 1 and report.status == "ERROR"
    assert report.results[0].first_rank is None
    assert "error payload" in report.results[0].error


@pytest.mark.parametrize("raw", ['{"hits":[{"id":1}]}', "plain text"])
def test_adapter_receives_original_text(raw):
    def adapt(value):
        assert value == raw
        return [{"id": 1}]

    report = SearchEval(search=lambda q: raw, cases=[SearchCase("q", 1)], result_adapter=adapt).run()
    assert report.results[0].first_rank == 1


def test_report_omits_external_value_error_messages():
    from pydantic import BaseModel

    class Credentials(BaseModel):
        password: int

    def search(query):
        if query == "backend":
            raise ValueError("sensitive-backend-value")
        Credentials.model_validate({"password": "sensitive-input-value"})

    report = SearchEval(search=search, cases=[SearchCase("backend", 1), SearchCase("validation", 2)]).run()
    assert [row.error for row in report.results] == ["ValueError", "ValidationError"]
    assert "sensitive" not in json.dumps(report.to_dict())


def _hook_eval():
    def search(query):
        if query == "bad":
            raise ValueError("backend")
        return [{"id": 1}]

    return SearchEval(search=search, cases=[SearchCase("good", 1), SearchCase("bad", 1)])


async def test_raising_case_end_hook_is_recorded_and_the_run_continues():
    def hook(case, row):
        raise KeyError("oops")

    report = await _hook_eval().arun(on_case_end=hook)
    assert [row.error for row in report.results] == [
        "hook: on_case_end KeyError: 'oops'",
        "ValueError; hook: on_case_end KeyError: 'oops'",
    ]


async def test_async_case_end_hook_is_rejected_without_an_unawaited_coroutine():
    import gc
    import warnings

    async def hook(case, row):
        pass

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        report = await _hook_eval().arun(on_case_end=hook)
        gc.collect()
    assert not [w for w in caught if issubclass(w.category, RuntimeWarning)]
    for row in report.results:
        assert "hook: on_case_end TypeError: presentation hooks must be sync callables" in row.error


async def test_sync_case_end_hook_runs_once_per_case():
    calls = []
    report = await _hook_eval().arun(on_case_end=lambda case, row: calls.append((case.query, row.query)))
    assert sorted(calls) == [("bad", "bad"), ("good", "good")]
    assert [row.error for row in report.results] == [None, "ValueError"]


@pytest.mark.asyncio
async def test_blocked_sync_worker_bounds_admission_without_starting_queued_calls():
    from threading import Event

    release = Event()
    calls = []

    def search(query):
        calls.append(query)
        release.wait(3)
        return []

    ev = SearchEval(
        search=search,
        cases=[SearchCase(q, 1) for q in ("blocked", "queued")],
        workers=1,
        timeout=0.05,
        queue_timeout=0.05,
    )
    try:
        report = await asyncio.wait_for(ev.arun(), 1)
        assert calls == ["blocked"]
        assert report.error_count == 2
        assert all("Timeout" in row.error for row in report.results)
    finally:
        release.set()
