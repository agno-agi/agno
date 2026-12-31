# reliability test log

## 28 December 2026

### db_logging.py and reliability_async.py

**Status:** PASS (offline)

**Description:** Replayed both examples with simulated responses and temporary storage.

**Result:** Missing results and rejected requests were surfaced. Successful runs exercised real tool dispatch.

---

## 2026-12-24 · Results and failure cases

The development and demo environments used temporary directories with network access blocked. Imports ran without credentials. Model responses came from local transport fixtures. All model examples raised a run error on a simulated provider rejection. SQLite files stayed in the temporary directories. The 49 focused performance and reliability unit tests passed in each environment.

### [db_logging.py](db_logging.py)

**PASS** A factorial call and a skipped call stored separate passing and failing verdicts. Each lookup used its own run ID. Missing rows and missing results raised clear errors.

### [reliability_async.py](reliability_async.py)

**PASS** The awaited evaluation passed for a factorial execution and listed a missing tool when the agent skipped it.

---

## 2026-12-24 · Earlier offline checks

Used the demo environment with a temporary working directory, network access blocked and provider keys unset. Paid paths used simulated model responses. Database writes stayed in temporary SQLite files.

### [db_logging.py](db_logging.py)

**PASS** The factorial check passed. Repeating it stored two records in temporary SQLite.

### [reliability_async.py](reliability_async.py)

**PASS** The awaited agent call and awaited reliability check completed and the factorial call passed.

---

## Earlier results

These results predate the current examples. Paths have been updated to the current layout.

Last run: 2026-07-19, with live `OPENAI_API_KEY`. `ReliabilityEval` matches tool
executions: expectations are satisfied only by clean tool executions.

### db_logging.py

**Status:** FAIL (environmental)

**Description:** Runs reliability evaluation and stores results in PostgreSQL.

**Result:** The evaluation itself reports PASSED under execution matching, but the db
logging step cannot connect: the file hardcodes `localhost:5432` while the repo's
`run_pgvector.sh` container maps `5532:5432`. Pre-existing port mismatch in this
cookbook's db_url; the eval logic itself passes.

---

### reliability_async.py

**Status:** PASS

**Description:** Runs reliability evaluation using `arun`.

**Result:** `factorial` matched as a clean execution; eval PASSED.

---

### single_tool_calls/calculator.py

**Status:** PASS

**Description:** Validates a single expected factorial tool call, including argument
validation.

**Result:** Both functions passed: expected tool matched as a clean execution and the
argument check matched against `ToolExecution.tool_args`.

---

### multiple_tool_calls/calculator.py

**Status:** PASS

**Description:** Validates expected multiply and exponentiate tool calls.

**Result:** PASSED; extra call correctly classified as additional under
`allow_additional_tool_calls=True`.

---

### team/ai_news.py

**Status:** PASS

**Description:** Validates team delegation and news-search tool calls.

**Result:** PASSED. Exercises the member-execution union: `delegate_task_to_member`
matched from the leader's executions and `search_news` from
`member_responses[0].tools`.

---

### 01_demo/evals (cross-reference)

`cookbook/01_demo/evals` reliability cases run through the suite; spot-checked
`local_wiki_reports_state_honestly` live on 2026-07-19: Judge PASS, Reliability PASS,
exit 0 under execution matching.

### team/ai_news.py

**Status:** PASS

**Description:** `OpenAIChat` rejects function tools for `gpt-5.6-luna`, so the team and member move to `OpenAIResponses`. The member's `WebSearchTools` is limited to `enable_search=False, enable_news=True`, so its calls match the expected `delegate_task_to_member` and `search_news`.

**Result:** `ReliabilityEval` reports PASSED.

---
