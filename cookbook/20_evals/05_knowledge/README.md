# Evaluate search and answers

Run from the repository root with the [demo environment](../README.md#try-it-offline). Both commands run offline.

```bash
.venvs/demo/bin/python cookbook/20_evals/05_knowledge/history.py
FULL_PAGE=1 .venvs/demo/bin/python cookbook/20_evals/05_knowledge/history.py
```

Compare tool calls and term coverage. The scores and costs in this example come from local fixtures. For the shorter commands below, activate the demo environment and change into `cookbook/20_evals/05_knowledge`.

The live answer suites need `OPENAI_API_KEY` and can incur charges. Use a dedicated copy of your PostgreSQL indexes for the two examples that query existing data. The vector backend can initialize tables. Check the URL and embedding settings before running either script.

## Measure ranking offline

```bash
python check_search.py --list
python check_search.py --tag howto
python check_search.py --json-output search.json
python questions.py
```

[check_search.py](check_search.py) ranks one correct path first and the other
second. The top-two requirement passes on the full run. The `howto` sample
shows the second-place result without checking the release thresholds.
Use a fresh output path to keep earlier reports.

[questions.py](questions.py) uses a registered tool to search two short pages
and gets the expected path from a `Case`. Change the source label to a missing
path to see how corpus validation distinguishes a stale label from a bad rank.

## Evaluate the answer

Start with [history.py](history.py). It runs offline and shows how a correct
answer can still require an extra tool call when a search excerpt is incomplete.

```bash
python history.py --list
python history.py --suite history-answers --list
python history.py --name recent-turns
```

The first command shows the available suites, case counts and default selections.
Select a suite to read its questions and tags. Add `--json-output cases.json`
to save the full structured listing. Discovery runs no models, searches or judges.
See [the complete comparison](#follow-one-question-from-search-to-answer) below.

## Evaluate retrieval

Run `python search.py` here for an offline example. For `indexes.py` use existing
indexes, matching embedders and credentials. Set `DB_URL`, `DOCS_URL`, `OPENAI_API_KEY` and
`RETURNS_CONTENT_ID`. Use the existing `guides` table and a published `/returns` page. These searches can incur embedding costs.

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

## Search diagnostics and provenance

A tag run such as `--tag lighting` or a limit runs the selected cases and
reports PASS or FAIL for them. Combine it with `--workers 4`. A search error
in a selected run reports ERROR and exits 2. Invalid datasets still raise in
Python or exit 2.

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

## Evaluate answers and search together

Run `python evaluate.py --list` or `python evaluate.py --suite products --workers 2`.
Running answers requires model credentials. Use `--suite answers --tag smoke`
or run both with `--json-output report.json`. In Python call
`run_evals([products, answers])` or `await arun_evals([products, answers])`.
The ordered results mapping retains each native report. Set metadata to a JSON
dictionary or resolver for run provenance. Quality failures return 1 and allow
the next evaluation to run. Invalid configuration raises or exits 2. Incomplete
agent execution exits 2. A failed search reports ERROR and exits 2.

Set the agent or team once on `EvalSuite`. Use `suite.run(agent=other)` to change it for one run. Each `Case` can override
`user_id`, `timeout_seconds`, `criteria`, `judge_model` and `short_circuit`.
Explicit JudgeScorer models are fixed.
Suite scorers precede case scorers. Give repeated checks distinct names with
`name=`. All must pass. The `scorers` array shows PASS, FAIL, ERROR or SKIPPED for
each check. `short_circuit=True` runs reliability and deterministic checks
before `JudgeScorer` and stops at the first failure.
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

Use `SearchCase("oak desk", "C1", tags=["furniture"])` for one expected
identifier or pass a list of acceptable identifiers. Try
`python evaluate.py --suite products --tag lighting --list` to preview
a tag offline. Omit `--list` to measure it as a sample. Name and tag filters apply together before `--limit`.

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

## Follow one question from search to answer

Run these commands from this directory. The guide, model, tool and judge in
`_history_fixture.py` run offline. Prices are fixtures. Timings come from the
actual stream and vary between runs.

```bash
python history.py --list
python history.py --suite history-search
python history.py --name recent-turns
python history.py --json-output before.json
FULL_PAGE=1 python history.py --json-output after.json
python history.py --compare before.json after.json
```

The first search hits the right page at rank one. The excerpt contains
`add_history_to_context` but omits `num_history_runs`. The agent calls
`read_history` and the answer passes. Expanding the same revision gives the
model both terms up front. Look at tool calls and reader cost to see what changed.

Define `Case(name, input, criteria=...)` once. Add
`retrieval=RetrievalExpectation(sources=[...], expected_terms=[...])` when
you know which pages and terms would help. `SearchCase.from_cases(questions)`
projects only text questions with sources. Keep independent search benchmarks
as ordinary SearchCase lists. `EvalSuite` uses the distinct page paths in the
agent's own PageContext. HitRate and MRR accept any listed source.
TermCoverage measures the fraction of labeled questions with every expected
term visible in the initial evidence, ignoring case. Tool recovery is recorded
separately. A missing observation is unknown. A completed empty search is a miss.
GroundednessScorer checks citations against observed revisions and can enforce
answer terms separately with `required_terms`.

Set `metrics=[HitRate(k=5), TermCoverage(), FirstText(95), Cost()]` to summarize
observations. Set `min_score`, `max_ms` or `max_cost` on the appropriate metric
to gate a full suite. Missing required measurements fail the gate.
FirstText starts before prefetch and stops on the first nonblank answer chunk.
CompletionTime includes follow-ups and excludes grading. Configuring either
requires both visible text and a completion event. Provider TTFT, when emitted,
belongs to the first model request. ToolCalls and Cost are per-case means.
Reader costs include follow-ups. Inspect `result.spend` for separate reader,
judge and combined subtotals with coverage. Missing prices stay unknown.
Use `result.measurements`, `result.by_tag` and each case's `retrieval`,
`timing` and `usage` in Python or saved JSON.

### Organize an application

| File | Responsibility |
|---|---|
| `questions.py` | Questions our users ask and what makes a good answer |
| `search.py` | Search dataset, metrics and thresholds |
| `agent.py` | Answer quality, grounding and performance configuration |
| `behavior.py` | Edge cases, failure handling and behavioral requirements |
| `__main__.py` | Run the evaluations |

Use `cli([search, release, probes], default_suites=[search.id, release.id])`.
Discover everything with `python -m evals --list`. Select probes explicitly with
`--suite`. Use `--tag` to select matching questions across the selected suites.
Overlapping tags count once overall and once in each group. A filter that leaves
out questions records `sampled=true` and skips thresholds; a filter that matches
every question checks them as a full run does.
Use `-v` for detailed case reports.
