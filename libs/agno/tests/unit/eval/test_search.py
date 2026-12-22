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
        SearchCase("hit", ["b", "c"], category="help"),
        SearchCase("near", ["g"], category="help"),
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
    assert [m.value for m in report.metrics] == [
        0.25,
        0.5,
        (0.5 + 1 / 7) / 4,
        max(r.latency_ms for r in report.results[:3]),
        0.25,
        0.125,
        0.05,
    ]
    assert report.by_category["help"][0].value == 0.5
    assert report.metrics[-1].passed is None
    assert report.error_count == 1 and report.status == "FAIL" and len(report.failures) == 4
    assert report.results[1] in report.misses(5) and report.results[1] not in report.misses(10)
    assert json.loads(json.dumps(report.to_dict()))["misses"]["5"] == ["near", "miss", "error"]
    assert Latency(50).aggregate([9, 3, 7, 6]) == 6
    assert Latency(95).aggregate(list(range(1, 21))) == 19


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
    assert sample.status == "SAMPLE" and not sample.failures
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
