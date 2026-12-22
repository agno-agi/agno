# Evaluate retrieval

Run `python search.py` here for an offline example. For `indexes.py` use existing
indexes, matching embedders and credentials. Set `DB_URL`, `DOCS_URL` and
`RETURNS_CONTENT_ID`. These searches can incur embedding costs.

Pass a list of `SearchCase(query, expected)` objects or dictionaries with those
keys. Optional fields include name, tags, category, metadata and expect_empty.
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
nearest rank (ceil of percentile times successful count divided by 100).
ErrorRate includes every query. Thresholds are inclusive and optional. Category
breakdowns are informational. Subclass Metric and implement score(row) for a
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

## Search diagnostics and provenance

Run `python diagnostic.py` offline or use `python evaluate.py --suite products --no-gate`.
With one search selected, `gate=False` works on run, arun, run_evals and
arun_evals. A full diagnostic reports DIAGNOSTIC and exits 0 even when
`would_pass` is false. Inspect metrics and failures for those thresholds.
A category run such as `--category lighting --no-gate` reports SAMPLE with
no verdict, even when every case belongs to that category. A limit or other
filter selecting a subset also reports SAMPLE.
Combine either mode with `--workers 4`. With gates disabled any search error
reports ERROR and exits 2, including in samples. Invalid datasets still raise
in Python or exit 2. Existing gated runs keep their metric policies.

Read `report.configuration` for per-evaluation settings and response and judge
model IDs. The native reports contain timings, thresholds, per-scorer model IDs
and run metrics including usage and cost when provided. Automatic fields live
outside caller `metadata` so even identically named keys remain independent.
Supply JSON or a sync or async resolver. Keep secrets out of metadata.

A search report's `corpus_revision` identifies the validation catalog only.
Searches sharing one page store object through the same Knowledge instance
reuse its setup and catalog within a single run_evals call. Each dataset still
validates page bodies at pinned revisions. Neither the search backend nor later
agent evidence reads are pinned to that snapshot. Check `configuration.validation_corpus`
for its Knowledge and embedding IDs. A custom search function may use a
different backend. Its model is unknown to Agno.

Use `cli(..., setup=prepare)` or `acli` for a zero-argument sync or async
preparation step after selection. Help, listing and invalid selectors skip it.
An application can check `agno.db.postgres.is_local_postgres_url(url, allowed_hosts=["dev-db"])`
before preparing storage. This helper only inspects explicit targets, without
connecting. Ambiguous or overridden targets return False. Control driver
overrides separately. Tunnels and proxies can forward a local port elsewhere.
Agno imposes no database locality policy.

## Evaluate answers and search together

Run `python evaluate.py --list` or `python evaluate.py --suite products --workers 2`.
Running answers requires model credentials. Use `--suite answers --tag smoke`
or run both with `--json-output report.json`. In Python call
`run_evals([products, answers])` or `await arun_evals([products, answers])`.
The ordered results mapping retains each native report. Set metadata to a JSON
dictionary or resolver for run provenance. Quality failures return 1 and allow
the next evaluation to run. Invalid configuration raises or exits 2. Incomplete
agent execution exits 2. Completed samples exit 0 and report SAMPLE.

Set the agent or team once on `EvalSuite`. Use `suite.run(agent=other)` to change it for one run. Each `Case` can override
`user_id`, `timeout_seconds`, `criteria`, `judge_model` and `short_circuit`.
Explicit JudgeScorer models are fixed.
Suite scorers precede case scorers. Give repeated checks distinct names with
`name=`. All must pass. Use a separate suite for cases with different shared
checks. The ordered scorers
array distinguishes PASS, FAIL, ERROR and SKIPPED. short_circuit=True runs
reliability and deterministic checks before JudgeScorer and stops at failure.
Use OutputScorer for text, regex, tool budget and follow-up checks. Pass
result_predicate to ToolCallScorer to check each clean ToolExecution.
Use ascore() or the suite runner for async predicates.

Criteria normally trigger an independent judge. Set use_case_criteria=True on
one JudgeScorer to grade them there. A numeric case requires a numeric judge
and must meet both thresholds. Its instructions and criteria are trusted.
Input, expected, output and reference are fenced as data. A reference can be
static or a sync/async function accepting run and optionally a keyword named
case. Missing and oversized evidence fail before the judge. Resolver outages
are execution errors and exit with code 2. Use CodeScorer for
application policy. Passing a single suite or list of Case objects retains the
original CLI and JSON contract.

AgentOS uses the same cases and stores the individual scores. Only register
trusted suites for one registered target. SearchEval stays local until search
targets have their own permission and queued execution model.

Use `SearchCase("oak desk", "C1", category="furniture")` for one expected
identifier or pass a list of acceptable identifiers. Try
`python evaluate.py --suite products --category lighting --list` to preview
a category offline. Omit `--list` to measure it as a sample. Category, name
and tag filters apply together before `--limit`.

## Inspect citations and grade claims

Run `python grounded.py` for an offline check and AgentOS registration.
Add `--run` to call both models. Numbered links reuse their first number. The
last line lists descriptive links in first-use order. Set style="markdown" for
ordinary inline links, require_sources=False to allow no citations, allowed_links
for non-evidence links and strip_suffix=".md" for extensionless site URLs.
Use `inspect_citations(answer, base_url)` to inspect URLs, paths and problems.
The parser covers inline Markdown links and the numbered format shown here.
It does not implement all Markdown extensions or reference-style definitions.

For published pages use `GroundednessScorer(model=model, knowledge=docs,
citations=citations)`. Only cited paths are read, once per unique path at the
revision found by the initial read. The character budget counts page bodies.
Set required_terms to enforce exact terms in both output and evidence. Ordinary
Knowledge searches the original question with the run user and the same
agent or team filters merged with the case filters. To grade against the exact
chunks or tool results used by the agent, supply a reference resolver such as
`reference=lambda run: run.references`.
Static and custom references use the serialized character count. No URL is fetched.
GroundednessScorer handles case criteria by default. Missing evidence is a
failure even if structural citations are optional. For a refusal, replace the
checks with a deterministic policy and an ordinary judge.

Migrate an existing benchmark by mapping its acceptable pages to expected and
using HitRate for the old any-page recall threshold. Keep the application search
function and set match_on="path". Replace a combined scorer with a list of checks
and short_circuit=True. Leave criteria on the case. Register a product subset via
`replace(release, id="product", cases=release.select(tag="product"))` (from `dataclasses`) and keep cases with side
effects local.

## Optional evidence and tool checks

Run `python optional_grounding.py --list` to see the delivery examples.
Use `GroundednessScorer(model=..., knowledge=docs, require_evidence=False)`
for clarifications and refusals. The default page citation policy then permits
no sources. An explicit CitationScorer always controls citation requirements.
Requiring citations still rejects an uncited answer. Requiring evidence still
rejects an empty evidence set even when citations are optional. Invalid links,
stale revisions, missing pages, failed lookups, required document terms and
the evidence budget apply in both modes. Reuse the same CitationScorer in the
suite and the judge to share parsing within a case.

The judge assesses unsupported claims and case criteria together. Without
evidence it receives an explicit notice. A clarification can pass and an invented
parameter should fail. This judgment depends on the model. Put deterministic
checks first with `short_circuit=True`. Only names in `include_tool_results`
send arguments, results and execution status to the judge. Choose tools whose
data is appropriate to share. Failed attempts can explain an outage. Paused
calls supply no evidence. See scorer details for `evidence_state`, page
revisions, tool count or a failure at `stage="evidence"`.

For live calls, `ToolCallScorer(validate_results=["search_orders"])` checks
the registered output contract even when the model sees plain text. Use
`expected_tools` to require a call. When grading recorded JSON, pass the
trusted type explicitly with `validate_results={"search_orders": Delivery}`.

`ToolCallScorer(expected_tools=["read"])` needs a clean execution.
`fail_on_error=["read"]` allows no calls but fails on any error, rejection
or pause, even before a successful retry. `forbidden_tools=["write"]` fails
on any recorded attempt. Only top-level executions count. Mocked results follow
the same rules. For malformed application payloads that report success, supply
`result_predicates={"read": valid_read}` to inspect each clean read. The
original `result_predicate` still applies to all clean calls. OutputScorer
character limits are inclusive and count the original response including whitespace.

## Test a search outage

Run `python search_outage.py --list` offline. With a published index, set
`DOCS_URL`, `DB_URL` and your model credentials to run the case. Both automatic
retrieval and the search tool see the outage. Page reads, listing and grep
stay available. Use `mock_search=(docs, SearchUnavailable())` to affect only
one Knowledge instance. Other tools still run normally.
