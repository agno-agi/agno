# Evaluate retrieval

Run `python search.py` here for an offline example. For `indexes.py` use existing
indexes, matching embedders and credentials. Set `DB_URL`, `DOCS_URL` and
`RETURNS_CONTENT_ID`. These searches can incur embedding costs.

Pass a list of `SearchCase(query, expected)` objects or dictionaries with those
keys. Optional fields include name, tags, metadata and expect_empty.
Use exactly one of `knowledge=` or `search=`. Knowledge uses content_id, falling
back to id. DocsKnowledge converts stored page paths into site paths. A search
function takes one query and returns a sequence, a results envelope, a JSON
envelope or ToolResult. Adapt other shapes with `result_adapter=lambda r: r.hits`.
A custom function defaults to id. Use `match_on="sku"` or
`match_on=lambda doc: doc.meta_data["source"]` for another key. Identifiers are
nonempty strings or integers. The first occurrence wins unless deduplicate=False.
Only DocsKnowledge normalizes paths. Knowledge and PgVector propagate search
exceptions during evaluation. A third-party backend that swallows errors and returns
an empty list cannot be distinguished from a valid empty result.

Call `run()` or `await arun()`. Use workers and timeout (seconds) to bound
search. Cancellation cannot interrupt running synchronous Python calls. The
thread pool bounds them until they return. Queue time is excluded from each deadline. Use backend deadlines as well.
`on_case_end(case, row)` receives progress. The report preserves dataset order.
Use name, tag or an evenly spaced limit to sample. Partial runs suppress gates.
Use `result.misses(5)` and inspect first_rank for near misses. The scores array
follows the configured metric order, including repeated metrics.

HitRate counts any acceptable result in the first k. Recall divides the distinct
matches by the number of distinct expected results. Precision divides relevant
positions by k even for short lists. MRR uses the first reciprocal rank within k.
All four average over queries including zeroes for failures. Latency measures
search in milliseconds after admission, before ranking and adaptation. It uses
the median at p50 and otherwise nearest rank (ceil of percentile times successful count divided by 100).
ErrorRate includes every query. Thresholds are inclusive and optional. Tag
breakdowns in `result.by_tag` are informational. Subclass Metric and implement score(row) for a
mean, or override aggregate(values) too. Default metrics are HitRate(5), MRR(10),
Latency(95) and ErrorRate without gates.

Optional corpus validation runs before search and raises on invalid data.
Use `corpus=docs` for bounded, revision-pinned reads of only the expected pages,
a Knowledge instance for content status and size checks (failed or processing
records are invalid, partial records are searchable), or a sync/async callback
returning True for retrievable, False for empty and None for missing. Set
expect_empty=True for known empty queries. They still count toward ErrorRate.
If any alternative gains content, update the dataset. Supply JSON-safe metadata
or a zero-argument resolver for model and index identifiers. Omit secrets.
