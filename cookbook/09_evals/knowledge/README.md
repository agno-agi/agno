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
Only DocsKnowledge normalizes paths. Knowledge and the vector stores in agno propagate
search exceptions during evaluation. A custom backend that swallows errors and returns
an empty list cannot be distinguished from a valid empty result.

Call `run()` or `await arun()`. Use `workers` and `timeout` (seconds) to bound
search. Synchronous calls and vector searches passed through `knowledge=`,
`search=knowledge.asearch` or `search=db.async_search` keep their slot until
they finish, even when the case has already timed out. This prevents a slow
PgVector query from overlapping its replacement when `workers=1`. Custom async
wrappers must manage any threads they start themselves.

Each case can wait up to `queue_timeout` (default 30 seconds) for capacity held
by timed-out calls. The search deadline starts after admission. Set backend
deadlines too. Python cannot interrupt a running thread, and `run()` can wait
for the event loop's default executor during shutdown.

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
ErrorRate includes every query. Thresholds are inclusive and optional.
A full run reports FAIL if a threshold fails. Otherwise it reports ERROR if every
retrievable case errored, even without thresholds. A successful search with no
hits counts as a miss. Cases marked expect_empty cannot mask a search outage. Tag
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
