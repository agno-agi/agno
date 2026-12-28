# Framework cookbook test log

## 28 December 2026 · Catalog review

**PASS** All 17 Python files passed the pattern check, Ruff and isolated imports in both interpreters. Both PostgreSQL search launchers passed in-process agent discovery with no model key. The [DSPy](dspy/TEST_LOG.md) and [LangGraph](langgraph/TEST_LOG.md) checks used simulated searches and blocked PostgreSQL connections.

## 28 December 2026 · Five LangGraph scripts

**PASS** [The station board and four model examples](langgraph/TEST_LOG.md) ran offline in both interpreters. Verified single-message fork state and saved tool messages. Repeated the tool session after separating the terminal status from the printed tool list.

## 28 December 2026 · AgentOS comparison

**PASS** The [six launchers](agent_os/TEST_LOG.md) passed in-process discovery in both interpreters. The two basic DSPy and LangGraph servers now share their canonical launchers with the AgentOS guide. Search apps still have separate checks below.

## 28 December 2026 · Standalone DSPy programs

**PASS** The [three standalone examples](dspy/TEST_LOG.md) passed with scripted predictions and streaming events. The trip planner now uses local SQLite. The search server retains PostgreSQL.

Earlier entries preserve the paths and filenames used during each test run.
See the final section for validation of the consolidated framework paths.

## Earlier navigation checks

### Harness entry-point migration — 2026-10-09

**Status:** PASS

**Description:** Updated navigation to the six rewritten Claude/Codex basic, tools and AgentOS examples. Existing session, cancellation, framework and managed-harness examples retain their paths.

**Result:** Local-link checks pass for the new root navigation. No active repository command references the six removed entry-point paths; old filenames in historical TEST_LOG entries are retained as historical evidence. This does not rerun or revalidate the remaining framework examples.


## Starting-example verification

See the final section for the latest Claude API/model update; earlier entries are historical evidence.

**Date:** 2026-10-09 (Europe/London)

**Source:** main `ff9b86d5be5245bd349e55c459bce45ba3d3cc21` plus this PR's cookbook/test changes, run from an isolated worktree before commit. The imported Agno path was the worktree's `libs/agno/agno/__init__.py`, not a released wheel or the user's checkout.

**Environment:** Python 3.12.8; editable Agno 3.1.2; SQLAlchemy 2.0.52; pytest 9.1.1. Fresh worktree development venv. Existing local CLI authentication; no credential values read or printed.

### Standalone and AgentOS acceptance

**Status:** PASS

**Description:** Ran the opt-in integration suite with both live-provider gates enabled. It launches six actual script executions and two actual AgentOS server processes. The servers receive two model requests each, one non-streaming and one SSE.

**Result:** 8 tests passed in 70.07 seconds, none skipped and no retries. Both providers returned correct shipping fees, real tool output and readable persisted run data. Fixture hashes were unchanged. See [Claude](../06_coding_agents/01_claude/TEST_LOG.md) and [Codex](../06_coding_agents/02_codex/TEST_LOG.md) for versions and per-example evidence. Two earlier native-SDK smoke runs also passed.

---

### Failed-run exit behavior

**Status:** PASS

**Description:** Invoked each basic.py with its model override set to invalid-harness-cookbook-model.

**Result:** Both providers returned an error and the example exited 1 at its terminal-status assertion. No retry or tool side effect was used to turn the failure into a pass.

---

### Reproduction

Follow [the coding agent testing guide](../06_coding_agents/TESTING.md). Raw test output, HTTP event JSON and stored run JSON were retained locally under the worktree's ignored .context directory. They are not committed. Model prose and event counts are observations, not fixed golden output.

### Static and repository gates

**Status:** PASS

**Description:** Ran both provider pattern checks, compileall, import checks, local Markdown-link checks, the required ./scripts/format.sh and ./scripts/validate.sh, and git diff --check.

**Result:** All eight runnable examples meet the structure pattern and import without launching a server or model run. All 27 checked relative links resolve. Full repository Ruff and mypy validation passes. The formatter's edits to 12 unrelated baseline files were restored, and validation passed again on the scoped tree. With no provider opt-in flags, all eight live tests skip as intended.

**Environment observation:** The first import check attempted SQLite directory creation under a sandbox-restricted path. Repeating with HARNESS_STATE_DIR pointing at a temporary writable directory passed; importing a server still initializes its database configuration, but does not launch HTTP or invoke a model.

---

### Minimal installation: test collection

**Status:** FAIL

**Description:** Created a second clean venv with only the README's Agno extras, the two pinned SDKs and pytest.

**Result:** Collection stopped before model calls because the repository's integration conftest imports pytest-asyncio. Updated TEST_PROMPT.md to install pytest-asyncio explicitly. This was a test-setup omission, not a harness execution failure; the rerun is recorded separately.

---

### Minimal installation: corrected acceptance run

**Status:** PASS

**Description:** Reran the same eight live cases in the clean quickstart venv after installing pytest-asyncio. Only editable agno[os,sqlite], the two pinned SDKs, pytest and pytest-asyncio (and their dependencies) were installed. No development extras were present.

**Result:** 8 passed in 74.15 seconds, none skipped, no automatic retries. All script, tool, HTTP/SSE, stored-result and fixture-integrity checks passed again. SQLAlchemy resolved to 2.1.4; pytest-asyncio was 1.4.0. Python, model IDs and SDK versions matched the first run. Both HTTP paths again stored two Claude Read results or one Codex shell result per run.


## Configuration update in the normal checkout — 2026-10-09

### Live and unit acceptance

**Status:** PASS

**Description:** Updated Claude examples to named configuration fields and
`claude-sonnet-5-5`, added native `ClaudeAgentOptions` reuse, and ran both providers
from `/Users/ab/code/agno` on `d36a67ebe4` plus this PR's uncommitted update.

**Result:** Nine live cases passed in 70.28s, covering six script launches, two
HTTP cases (two model runs each), and one typed-options model run. The final
async/timeout form of the typed-options test also passed separately in 2.88s.
All 192 external-agent unit tests passed; the final focused Claude suite passed
45 cases. With opt-in flags absent, all nine live tests skip.

Claude SDK 0.2.165 / CLI 2.1.294 used `claude-sonnet-5-5`; Codex SDK/CLI 0.162.1
used `gpt-5.6-luna`. The user's shortened `sonnet-5-5` failed first in the native
SDK; the full model ID was then supplied by the user and passed. See the Claude
log for the failed attempt. Test output and HTTP captures are retained under
this checkout's ignored `.context/claude-dx/` directory.

---

### Repository validation environment

**Status:** FAIL

**Description:** The first full validation in the shared `.venv` encountered
32 mypy errors in unrelated database and optional-provider modules. Six
SQLAlchemy errors were also reproduced with the unchanged adapter through
mypy's shadow-file option.

**Result:** Kept framework changes scoped. Aligned local SQLAlchemy from 2.1.4
to the previously validated 2.0.52. Created a clean validation environment in
this same checkout with editable agno[dev], agnoctl[dev], both pinned harness
SDKs and SQLAlchemy 2.0.52, avoiding unrelated optional-provider packages.

---

### Clean repository validation

**Status:** PASS

**Description:** Ran `./scripts/format.sh` and `./scripts/validate.sh`;
restored formatter-only changes to unrelated files. Verified the scoped final
Python files with Ruff formatting/lint and the Claude cookbook pattern checker.

**Result:** Full validation passed in `.venvs/claude-dx-validation` (1111 Agno
and 21 agnoctl files checked by mypy). Final validation passed again after the
test updates. These checks do not establish disconnect recovery, native
transcript restoration or production isolation.


## Shared adapter DX for 3.2 — 2026-10-09

**Source:** `924d4ceb90` plus this PR's adapter API update, in the normal checkout
`/Users/ab/code/agno`. No worktree was used for this update.

### Constructors, typing, rendering and AgentOS regressions

**Status:** PASS

**Description:** Ran `libs/agno/tests/unit/agents` together with the AgentOS
schema, external background-stream and A2A interface unit modules. Tests cover
all built-in keyword-only signatures, configuration grouping, read-only SDK
identity, legacy metadata, explicit media rejection, sync/async rendering,
terminal persistence before printer exceptions, and static return types.

**Result:** 265 passed in 50.47s, including 55 new DX tests. Python 3.9.25 ran
99 runtime cases successfully (one mypy-only test skipped because mypy was not
installed in that environment). Python 3.9 checks used fake SDKs, not live native
SDK packages. The main validation environment remains Python 3.12.8.

The initial typing checks exposed an incorrect shared async return annotation
and an incomplete cancellation-service type union; both are corrected. The
first repository validation found a renderer-list annotation error, corrected
before the final successful run.

---

### Live examples with the shared printer

**Status:** PASS

**Description:** Reran all nine opt-in acceptance cases, including both updated
`basic.py` printers, native SDK comparisons, tool scripts, real HTTP/SSE and
persisted tool results, and native Claude options reuse.

**Result:** 9 passed in 61.99s; no skips or automatic retries. Claude used
`claude-sonnet-5-5`; Codex used `gpt-5.6-luna`. SDK/CLI versions match the previous
configuration update. Without opt-in flags, all nine cases skip as intended.
Raw results are in this checkout's ignored `.context/external-dx/` directory.

---

### Final repository gates

**Status:** PASS

**Description:** Ran required `./scripts/format.sh` and `./scripts/validate.sh`
in `.venvs/claude-dx-validation`; restored the formatter's unrelated baseline
edits. Ran both provider pattern checks, compileall and whitespace checks.

**Result:** Ruff and mypy pass (1113 Agno and 21 agnoctl source files); both
four-file provider pattern checks pass. The runtime SDK packages are optional
for construction. Native skill/plugin execution, disconnect recovery, durable
retry, multi-replica deployment and sandbox isolation are not established by
these checks.


### Live failed-run printing

**Status:** PASS

**Description:** Loaded each basic example without its main block, changed the
model only in memory to `invalid-harness-cookbook-model`, and invoked the printer.

**Result:** Both native providers rejected the request. Each wrapper displayed
`Run failed` and `Status: ERROR`, raised `AgentRunException`, and exited 1.
No example source or model default was changed, and neither check was retried.


## Claude live acceptance without explicit limits — 2026-10-09

### native_sdk.py, basic.py, tools.py, agent_os.py and typed options

**Status:** PASS

**Description:** Ran the five Claude acceptance cases on clean source
`78f321ba9ddd3d7c32221ced4c8d9df0c61dff96` from `/Users/ab/code/agno`, after
removing explicit turn and dollar limits. Command:

```bash
AGNO_TEST_CLAUDE_SDK=1 .venvs/claude-dx-validation/bin/python -m pytest \
  libs/agno/tests/integration/agents/test_harness_cookbooks.py -k claude -q
```

**Result:** 5 passed, 4 Codex cases deselected, in 29.47s. No skips or automatic
retries. This made six successful model calls: three standalone examples, two
AgentOS HTTP runs (non-streaming and SSE), and native-options reuse. Native and
wrapped basic answers correctly gave zero shipping at the threshold. The tools
script and both HTTP outputs correctly gave fees 8, 0, 0; each HTTP run stored
two Read results and COMPLETED status with no metadata warnings. Fixture hashes
were unchanged. The input native options retained their original configuration.

**Environment:** Python 3.12.8; editable Agno 3.1.2 imported from this checkout;
Claude SDK 0.2.165 / CLI 2.1.294; literal model `claude-sonnet-5-5`; SQLAlchemy
2.0.52; pytest 9.1.1 and pytest-asyncio 1.4.0. Existing local CLI authentication
was used without reading or logging credentials. Output, HTTP events and stored
results are retained locally under `.context/claude-live-no-limits/`.

### Live failure behavior

**Status:** PASS

**Description:** Loaded the current basic example, set an invalid model only
in memory and invoked its printer. No source defaults were changed.

**Result:** Claude rejected the model; the wrapper displayed `Run failed` and
`Status: ERROR`, raised `AgentRunException` and exited 1. No retry was performed.

These results verify the current Claude cookbook flows. They do not establish
live history/resume, compaction, disconnect survival, durable retries,
multi-replica recovery, skill/plugin execution or sandbox isolation.


### Claude streamed tools through print_response — 2026-10-09

**Status:** PASS

**Description:** Simplified `claude/tools.py` to
`result = agent.print_response(prompt, stream=True)`. The live test executes
its actual main block, checks the Tool Calls panel, and reads the returned
RunOutput to verify successful tool results contain both fixture files.

**Result:** 1 passed, 8 deselected in 6.71s, without retries, using
`AGNO_TEST_CLAUDE_SDK=1` and `-k 'claude and tools'`. Claude returned COMPLETED,
two successful Read results and correct shipping fees. Fixture hashes remained
unchanged. Tested `e1d1f5a48c` plus this update in the normal checkout, with the
same SDK/model environment as the preceding live acceptance run. Required
format/validation scripts and the provider pattern check passed. Raw evidence
is retained under `.context/claude-tools-printer/`.


## Consolidated framework paths — 2026-10-09

### Claude and Codex starting examples

**Status:** PASS

**Description:** Kept all cookbook integrations under `cookbook/06_coding_agents`.
Restored the original `claude_basic.py`, `claude_tools.py`, `claude_agentos.py`
and matching Codex entry-point paths; added each provider's `*_native_sdk.py`
alongside its existing advanced examples. Merged guides and historical logs,
updated the acceptance suite, and moved the shared fixture into this directory.

**Result:** All nine live acceptance cases passed in 60.23s, without skips or
retries, using both provider opt-in flags. Six script executions, four HTTP/SSE
model requests and native Claude options reuse completed. HTTP results contained
two Claude Read results or one Codex shell result per run, correct fees of 8,
0, 0, and no metadata warnings. Fixture hashes were unchanged. Without opt-in
flags, all nine cases skip. Eight starting-example pattern checks, 80 relative
links, compileall, required full format/validation and whitespace checks pass.
All 52 original framework files are present; no active commands point to the
retired cookbook directory. Advanced examples were preserved, not rerun.

**Source/environment:** `1d91efd765` plus the consolidation in the normal checkout
`/Users/ab/code/agno`; Python 3.12.8; editable Agno; Claude SDK 0.2.165 with
`claude-sonnet-5-5`; Codex SDK 0.162.1 with `gpt-5.6-luna`; SQLAlchemy 2.0.52.
Existing CLI authentication was used without logging credentials. Raw evidence
is retained locally in `.context/frameworks-consolidation/`. The earlier limits
on recovery, compaction, skills/plugins and deployment validation still apply.


## Codex configuration DX — 2026-10-09

**Status:** PASS

**Description:** Added native client options, typed thread/turn options, consistent
named-setting precedence and ephemeral session bookkeeping, explicit unsupported
input errors, top-level MCP configuration and the shared Codex tools printer.

**Result:** 280 combined regression cases pass (37 Codex cases, 15 new). Python 3.9
passes 90 Codex/shared-DX cases with two SDK/mypy-dependent skips. All five Codex
live acceptance cases pass in 40.98s without retries or skips; Claude was deselected.
The updated MCP example also completes against the real Agno docs server.
Full format/validation, compile, whitespace and eight starting-example pattern
checks pass. All ten live cases skip without opt-in flags. Detailed commands,
versions, results and limits are in [Codex TEST_LOG](../06_coding_agents/02_codex/TEST_LOG.md#codex-configuration-dx--2026-10-09).

Tested from `42e8d4191d` plus the Codex update in the normal checkout, using
Python 3.12.8, openai-codex / CLI 0.162.1 and `gpt-5.6-luna`. Evidence is retained
locally in `.context/codex-dx/`. Previous Claude results remain above; the prior
limits on recovery, durability and deployment claims still apply.


## Streaming examples — 2026-10-09

**Status:** PASS

**Description:** Stream the basic and native SDK comparisons, use streaming
printers in the structured-output and transcript examples, and show SSE first
in the HTTP commands. Existing tool/session/MCP printers already streamed.
Explicit non-streaming API acceptance coverage remains in place.

**Result:** All ten live acceptance cases pass in 60.88s without skips or retries.
Both native examples assert receipt of text deltas. The live Codex structured
output example returns valid JSON with the expected movie fields after streaming.
The live Claude transcript example streams both turns and passes its SQLite
mirror/resume/append assertions across two agent instances with separate working
directories. This is a local exercise, not a multi-machine recovery test.
All 13 interactive printer calls explicitly set `stream=True`; eight starting
examples pass pattern checks. Compile, whitespace and the required full format
and validation scripts pass. No framework defaults were changed.

**Test harness correction:** The first transcript verification wrapper forwarded
its own arguments into argparse and exited 2 before a model call. Running the
script directly corrected that wrapper issue and exited 0. Both logs are retained.

**Source/environment:** `9f22383c53` plus these example changes in the normal
checkout, using `.venvs/claude-dx-validation`, Python 3.12.8, Claude SDK 0.2.165
with `claude-sonnet-5-5`, and Codex SDK/CLI 0.162.1 with `gpt-5.6-luna`.
Existing local CLI authentication was used, with ANTHROPIC_API_KEY unset.
Logs and acceptance artifacts are in `.context/harness-streaming/`.

```bash
AGNO_TEST_CLAUDE_SDK=1 AGNO_TEST_CODEX_SDK=1 python -m pytest \
  libs/agno/tests/integration/agents/test_harness_cookbooks.py -q
python cookbook/06_coding_agents/02_codex/codex_structured_output.py
python cookbook/06_coding_agents/01_claude/transcript_store.py
```

## DX/media integration with current main — 2026-10-10

**Status:** PASS (deterministic checks; no new live-provider calls)

**Source:** DX/media head `d5ee0a5037c649a7ba7a7367e40d2368443a4fb9`
combined with main `24bc39f137f7f5fb5b1df89e3065914e01c0e901`.
Preserves retries, compaction, metrics and stored events alongside media and DX.

**Description:** Resolved the adapter and test conflicts, and extended both
providers' failed-attempt tool-history regressions to stage a file on every
attempt, retain it in the stored input, and clean the workspace afterward.
The public typing fixture retains imported types while suppressing dependency
implementation diagnostics; full repository mypy remains a separate gate.

**Result:** 433 external-agent tests pass with `.venv/bin/python`. Another 20
schema, background-stream and historical cancellation regression cases pass.
The earlier classification-read regression assumes immediate queue settlement
and times out under the new deferred-lease behavior; the current replacement
regression passes within the 433-case suite and checks no re-execution before
reclaim and final permanent failure after lease expiry.

Full format and validation pass with `.venvs/claude-dx-validation` activated.
The general `.venv` full validation instead reports 26 typing errors across five
unrelated model integration files with its installed dependencies; these were
not changed. No live SDK calls, new soak, provider-authentication claim, or
final release certification is included in this result.

## Structured-output integration refresh — 2026-10-11

**Status:** PASS (deterministic regression checks; no live calls)

**Source:** DX head `49534cb6572490bdb59ae80c7606348ed179be7c` combined
with main `107f535248e73332061ee705c6b00d1c1d3f3e4f` (including #10959,
#10965 and #10968). Nine conflicts reconciled without dropping media or native
option copying/precedence. Codex's structured-output cookbook retains the
streaming response printer and now inspects the parsed final model/dict.

**Result:** 474 adapter, schema and background-stream tests pass. New combined
cases verify attachments plus parsed structured output on both providers in
streaming and nonstreaming modes. Constructor typing also covers model schemas.
Full format/validation passes in `.venvs/claude-dx-validation`. These checks do
not include the unmerged session-busy, A2A or DB-skills stacks, and do not replace
final live release acceptance.

## Session-busy and replay integration refresh — 2026-10-11

**Status:** PASS (deterministic regression checks; no live calls)

**Source:** DX head `c88e47d54de487f4d14b95c684a4c3e5889e8d0f` combined
with main `dbdca9ac6d9de6604383e6f4f04653a8244eb3c7` (#10958, including #10962).
Eight conflicted files reconciled. Preserved session claim/release, terminal event
index persistence, busy error details, media inputs on every terminal outcome,
typed options, schema parsing and both sets of regression tests.

**Result:** 620 adapter, schema, background-stream, database replay, queue worker,
queue store and WebSocket replay tests pass, including the public typing fixture.
Full `./scripts/format.sh` and `./scripts/validate.sh` pass using
`.venvs/claude-dx-validation` (1115 Agno and 21 agnoctl mypy files).
API/session metadata emits only `sdk`; old persisted `framework` remains readable.
No new live calls or soak. Earlier live evidence remains pinned to its original
revision. The instance-local session guard is not a distributed atomic claim;
the READMEs now explicitly require application-side same-session serialization.

## Final DX review — 2026-10-11

**Status:** PASS (local deterministic checks; live provider acceptance not rerun)

**Source:** Reviewed `0ef72a0dc2e98f31c21f01f3700bbe67604130c2` against main
`dbdca9ac6d9de6604383e6f4f04653a8244eb3c7`, then applied the workspace fix below.

**Finding and fix:** Media staging used only the adapter's named `cwd`, ignoring
native Claude options and Codex thread/turn options. Relative workspaces also
produced paths that the harness could resolve relative to its already-changed
working directory. Staging, recorded upload roots and cleanup now use the
resolved configuration workspace and absolute paths. Twenty targeted cases
cover named/native/legacy/relative configuration, streaming, schema output and
cleanup; 15 reproduced the defect before the fix and all 20 pass afterward.

**Result:** The expanded `libs/agno/tests/unit/agents`, `unit/os`, and `unit/run`
suite produced 4,467 passes and 23 skips, with 17 local HTTP tests blocked by the
execution sandbox's socket-bind restriction. Rerunning their entire
`test_public_json_bounds.py` file with loopback access passes all 29 cases,
including those 17: 4,484 unique passing cases across the runs. An initial
collection failure was resolved by installing the repository's optional
`pyTelegramBotAPI` dependency in the isolated validation environment. First
failures remain in the local review artifacts. No product failure remains in
these executed checks.

Full format/validation passes in `.venvs/claude-dx-validation` (1115 Agno and 21
agnoctl mypy files). All three review threads were resolved and the reviewed
pre-fix head's GitHub checks were green. The workspace-fix commit requires its
own CI result. No live model calls, new soak or changes to the cumulative call
budget. Distributed same-session serialization and final provider release
acceptance remain separate from this DX merge review.

### Session API SDK metadata (2026-10-12)

**Status:** PASS

**Description:** Verified the session metadata example in `README.md` against
local sync and async SQLite databases through the actual session router. Reads
covered `/sessions` with pagination and table selection, session detail, session
runs, and single-run detail, including session-type auto-detection.

**Result:** External records expose `metadata.sdk` (`codex`, `claude-agent-sdk`,
`langgraph`, or a custom SDK identifier), matching the agents API. Existing
`agent_data.framework` records also work. Native/unlabelled records are not
assigned an SDK. Existing metadata and database records remain unchanged, and
member runs do not inherit another agent's SDK. The 19 new metadata tests passed;
existing session/schema, MCP, adapter compatibility, and run-event regression
tests also passed (200 distinct tests total). Targeted lint, formatting, and
production type checks passed. The supplied localhost:7777 API was unavailable,
so its specific stored session could not be checked.

---

## Offline verification, 2026-12-24

The quickstart and server modules passed static checks only. Model responses were intercepted and temporary SQLite stood in for PostgreSQL.

### dspy/dspy_basic.py, dspy/dspy_session.py, dspy/dspy_tools.py

**Status:** PASS (offline)

**Description:** Built the DSPy programs and intercepted response printing.

**Result:** Observed two basic prompts, three turns sharing one session and one ReAct prompt.

---

### langgraph/langgraph_basic.py, langgraph/langgraph_session.py, langgraph/langgraph_tools.py, langgraph/langgraph_tools_session.py

**Status:** PASS (offline)

**Description:** Compiled the graphs with a substitute model. Exercised both local tools in each tools example.

**Result:** Tokyo fixtures returned the expected values. Each session example submitted three prompts on the same session.

---

### langgraph/langgraph_time_travel.py

**Status:** PASS (offline)

**Description:** Supplied two history entries in reverse order.

**Result:** Replay and fork both chose the first question.

---

## 25 December 2026 · Isolated AgentOS app checks

Each app was imported in a fresh development and demo interpreter with
a disposable home and working directory. In-process requests to the agent
list and the registered agent's detail route returned HTTP 200. The run
route was present in OpenAPI. No server port was opened. No live models,
search services, credentials or PostgreSQL connections were used. Streaming
and session persistence were outside these checks.

### [dspy/dspy_agentos.py](agent_os/dspy_agent.py)

**Status:** PASS (offline construction)

**Description:** Check the ChainOfThought program and its registration.

**Result:** Registered `dspy-assistant`. Development DSPy 3.5.1 created no
cache files on import. Demo DSPy 3.3.1 initialized a disk cache under
`~/.dspy_cache`. Setting `DSPY_CACHEDIR` redirected it to another temporary
directory. Neither run wrote application data in the working directory.

### [dspy/dspy_session_agentos.py](dspy/dspy_session_agentos.py)

**Status:** PASS (offline construction and tool fixture)

**Description:** Inspect the ReAct program and exercise its search formatter
with simulated results.

**Result:** The previous `dspy-search` detail URL returned 404. The documented
ID now matches `dspy-search-agent`. The search wrapper requested up to three
results and handled both a sample and an empty list. Only the demo version
of DSPy created cache files on import. Redirecting its cache worked. The
PostgreSQL adapter was configured without connecting.

### [langgraph/langgraph_agentos.py](agent_os/langgraph_agent.py)

**Status:** PASS (offline construction and graph)

**Description:** Inspect the chatbot registration and invoke the compiled
graph with model generation intercepted.

**Result:** Registered `langgraph-chatbot` without a key or files. One
simulated model reply passed through the chatbot node into the result.

### [langgraph/langgraph_session_agentos.py](langgraph/langgraph_session_agentos.py)

**Status:** Missing optional dependency in both environments. PASS offline
with the dependency supplied from a local cache.

**Description:** Both environments lacked `langchain-community`. With
version 0.4.2 on the import path, compare app construction, tool binding
and routing before and after the change.

**Result:** The previous app required a key on import. Its `langgraph-search`
detail URL returned 404. The updated app exposed `langgraph-search-agent`
without credentials and checked for a key only on first model use. With a
placeholder key and intercepted generation and search, both graph steps
reused one model. The search wrapper received the requested limit of three
instead of the previous four. A message without tool calls ended the branch.
The PostgreSQL adapter was configured without connecting.
