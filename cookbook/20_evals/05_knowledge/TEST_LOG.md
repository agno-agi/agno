# knowledge test log

## 28 December 2026

### history.py, search.py and check_search.py

**Status:** PASS (offline)

**Description:** Ran local search and both history modes, checked the guide ranking and listed the answer cases.

**Result:** Both history cases passed. Expanding the page reduced tool calls from one to zero per case. Published indexes were not queried.

---

### [history.py](history.py) · 2026-12-25

**Status:** PASS offline in both development and demo environments.

**Description:** Listed both suites, then selected the single `recent-turns`
case with `--suite history-answers --name recent-turns`. Repeated it with
`FULL_PAGE=1`. Network access was blocked.

**Result:** Both answers passed with a citation to revision r17. The excerpt
needed one tool call to recover `num_history_runs`. The full page needed
none. The reader, judge and costs are fixtures.

---

## 2026-12-25 · Offline retrieval

### [check_search.py](check_search.py)

**Status:** PASS in both development and demo environments.

**Description:** Checked case discovery, tag filtering, JSON export, one miss
at rank one, an absent result and a simulated outage.

**Result:** Hit rates were 0.5 at rank one and 1 at rank two. MRR was 0.75.
The sample skipped thresholds. The missing result failed the full run and the
outage returned an error.

### [questions.py](questions.py)

**Status:** PASS in both environments.

**Description:** Ran the registered search tool with source labels derived
from an answer case, then checked stale and empty sources separately.

**Result:** The tool-call guide ranked first. Missing and empty pages produced
distinct errors. The offline [history.py](history.py) comparison still passed
both answer cases with and without full-page expansion. No network was used.

---

## 2026-12-24 · Guide examples

**Status:** PASS offline in both development and demo environments.

**Description:** Ran with empty working directories and network access blocked.
The examples imported without output, files in those directories, environment
changes or model calls. All state was temporary.

**Result:** [history.py](history.py) passed both cases with and without
`FULL_PAGE=1`. Expanding the local fixture page reduced the number of tool
calls from one per case to zero. No API key or hosted model was used.

## 2026-12-24 · Offline checks

Used the demo environment with a temporary working directory, network access blocked and provider keys unset. Paid paths used simulated model responses. Database writes stayed in temporary SQLite files.

### [_history_fixture.py](_history_fixture.py)

**PASS** The helper supplied the scripted reader, judge and offline history guide.

### [evaluate.py](evaluate.py)

**PASS** Listed the two suites and ran product search locally. The answer suite completed with model fixtures.

### [grounded.py](grounded.py)

**PASS** Checked citations directly and exercised the optional answer path with fixtures.

### [history.py](history.py)

**PASS** Both runs passed two cases. Full page expansion reduced average tool calls from one to zero. Compared the two JSON reports.

### [indexes.py](indexes.py)

**PASS** Preflight only. Missing variables were reported before any database access. Real index queries remain untested.

### [optional_grounding.py](optional_grounding.py)

**PASS** Listed three delivery cases and completed the suite with the local order tool and model fixtures.

### [search.py](search.py)

**PASS** Ran both searches and the lighting filter with no provider or database.

### [search_outage.py](search_outage.py)

**PASS** Listed the fallback case without database configuration and confirmed a clear error on missing DB_URL. No live outage run.

---

## Earlier results

These results predate the current examples. Paths have been updated to the current layout.

**Status:** PASS

**Description:** Ran the offline product lookup.

**Result:** Duplicate SKUs collapsed and the second distinct product matched.

---

### indexes.py

The import requires pgvector. Database and embedding execution requires prepared indexes and credentials and was left untested.

---

### evaluate.py

**Status:** PASS

**Description:** Listed the answer case with its shared suite agent using `--list` and ran `--suite products --workers 2`.

**Result:** Both evaluations listed offline. Only the product search ran. The model-backed answer was not executed.

---

### grounded.py

**Status:** PASS

**Description:** Registered the suite with a shared agent on AgentOS and checked the example Markdown.

**Result:** The citation resolved to /returns and passed. No provider calls.

### optional_grounding.py

**Status:** PASS

**Description:** Ran `python cookbook/20_evals/05_knowledge/optional_grounding.py --list`.

**Result:** Listed all three cases with the suite agent and typed order lookup validation offline. Judge tests use deterministic responses.

---

### search_outage.py

**Status:** PASS

**Description:** Ran the offline listing for the shared guides suite.

**Result:** Listed search-down without calling a provider or reading an index.

---

### optional_grounding.py

**Status:** PASS

**Description:** Ran `python cookbook/20_evals/05_knowledge/optional_grounding.py --list` offline.

**Result:** The grouped CLI listed clarify, refuse and delivery on both runs, including the separately named order ID check. No hosted model was called.

---

### knowledge/history.py and _history_fixture.py

**Status:** PASS

**Description:** Ran offline discovery, projected search, a single case and the answer suite.

**Result:** The excerpt led to a tool read and two passing answers. The expanded page supplied the missing term directly.

---

### knowledge/search.py, evaluate.py and grounded.py

**Status:** PASS

**Description:** Ran the offline examples, including products discovery with the lighting tag and grounded registration without --run.

**Result:** Search reports serialized, the filtered listing succeeded and grounding registered without model calls.

---

### knowledge/history.py and evaluate.py discovery

**Status:** PASS

**Description:** Ran history.py --list, --suite history-answers --list and --name recent-turns. Ran evaluate.py --list and --suite products --tag lighting --list.

**Result:** The overview showed suite types, case counts and defaults. Selected suites showed questions, names and available tags. The history case passed offline.

---

### knowledge/search.py and grounded.py

**Status:** PASS

**Description:** Rechecked the offline search and grounding examples after the discovery changes.

**Result:** Both completed without live model calls.

---

### search.py

**Status:** PASS

**Description:** Ran the full lookup and the lighting tag offline.

**Result:** The scalar and multiple identifiers matched. The tag run reported PASS for the selected cases.

---

### search.py (PR #12608)

**Status:** PASS

**Description:** Ran `cookbook/20_evals/05_knowledge/search.py` on the original PR and the local changes.

**Result:** The full product run passed with first ranks 1 and 2. The lighting sample reported PASS with sampled=True and rank 2.

---

### indexes.py (PR #12608)

**Status:** PASS

**Description:** Ran `cookbook/20_evals/05_knowledge/indexes.py` against disposable PostgreSQL with pgvector, three product chunks, two published local pages and deterministic embeddings on the original PR and the local changes.

**Result:** Both reports ranked the returns content first with zero errors. The page report recorded a corpus revision.

---
