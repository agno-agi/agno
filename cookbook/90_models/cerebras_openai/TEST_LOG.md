# TEST_LOG

## 2026-12-24 · Offline request checks

**Status:** PASS in development and demo environments.

**Description:** Imported each script without credentials. Imports wrote no files and printed nothing. Intercepted SDK requests before transmission and returned simulated responses. Loaded cached Cerebras SDKs (2.0.0 and 1.91.0). Demo checks used the development LanceDB package.

**Result:** Checked the OpenAI-compatible Cerebras endpoint, model IDs and response handling. Live access, pricing, model availability and answer quality remain unverified.

- [basic.py](basic.py) sent one request per invocation with all four combinations of sync, async and streaming.
- [tool_use.py](tool_use.py) handled a tool call in all four modes and returned simulated search results to the model.
- [oss_gpt.py](oss_gpt.py) completed a second search task with a simulated tool result.
- [db.py](db.py) reused the meeting details in a second request. Each run started with fresh SQLite storage.
- [knowledge.py](knowledge.py) indexed and retrieved the recipe twice using temporary LanceDB stores and simulated OpenAI embeddings.
- [structured_output.py](structured_output.py) parsed valid movie data and surfaced invalid responses.

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. The OpenAI client serialized requests and received simulated HTTP responses. Repeated with the locally cached native SDK (Cerebras 2.0.0 and 1.91.0) in place of import stand-ins.

| Script | Status | Observed offline |
| --- | --- | --- |
| [oss_gpt.py](oss_gpt.py) | PASS | Search results returned to the agent over a simulated OpenAI stream. |

Tested 2026-08-31 against `gpt-oss-120b`, agno @ main (1b7800746), with a live
`CEREBRAS_API_KEY` (and `OPENAI_API_KEY` for the embedder) and Postgres started
via `cookbook/scripts/run_pgvector.sh`. `oss_gpt.py` was not run.

### basic.py

**Status:** PASS

**Description:** Runs the same prompt through all four variants: sync,
sync + streaming, async, and async + streaming.

**Result:** All four variants returned complete responses.

---

### db.py

**Status:** PASS

**Description:** Two sequential questions with `add_history_to_context=True`
and session history persisted through `PostgresDb`.

**Result:** Both questions answered; the second ("What is their national anthem
called?") correctly resolved "their" to Canada from the persisted history.

---

### knowledge.py

**Status:** PASS

**Description:** Inserts the Thai recipes PDF into PgVector (OpenAI embedder),
then asks the agent a question answerable only from the PDF.

**Result:** 14 documents upserted; the agent retrieved 10 documents and
answered the Thai curry question with the recipe content from the PDF, citing
the cookbook page.

---

### structured_output.py

**Status:** PASS

**Description:** Structured output via `output_schema=MovieScript`.

**Result:** Returned a valid `MovieScript` JSON object. No strict-mode
complaints from the API.

---

### tool_use.py

**Status:** PASS (transient rate limiting disclosed)

**Description:** Web-search tool use through all four variants (sync,
sync + streaming, async, async + streaming).

**Result:** Across two full passes: the first pass completed all four variants
cleanly; the second pass completed 2 of 4, with the other two failing on
transient Cerebras 429 `queue_exceeded` ("high traffic") errors under
back-to-back load. Not a model or code issue, but expect occasional 429s when
running the variants in quick succession. Tool calls now run in parallel
(steps with 2 and 5 calls at once were observed) — the previous model id
forced `parallel_tool_calls=False` via a library special-case that no longer
matches.

---

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `oss_gpt.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. The optional SDK was unavailable, so a substitute model class also handled setup. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno and script logic.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/cerebras_openai/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/cerebras_openai/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.
