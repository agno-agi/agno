# Test Log

## 28 December 2026 · Follow stored results

**PASS** Imported eight files and ran the seven SQLite examples twice in each interpreter. Used scripted provider responses for real tool calls. Verified warehouse C, order 777, inventory expiry, file cleanup, session ownership, report pagination and both JSON excerpts. A skipped catalog lookup now reports the missing tool. The missing OFFLOAD_DB_URL check stops before connecting.

**Blocked** The disposable PostgreSQL server could not start because the host had no available shared memory segment. The database queries in postgres_layout.py were not exercised in this pass.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### result_store.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/20_result_offloading/result_store.py` from the repository root.

**Result:** A 2,000-line report returned a first page and a next start line of 6 without a model.

---

### focused_readback.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/20_result_offloading/focused_readback.py` from the repository root.

**Result:** Sync and async excerpts returned the expected AGENTIC marker without a model.

---

### offload_tool_results.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/20_result_offloading/offload_tool_results.py` from the repository root.

**Result:** The catalog tool ran and the script printed the saved tool message.

---

### where_results_live.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/20_result_offloading/where_results_live.py` from the repository root.

**Result:** The local access log lookup returned a stored result and the script inspected its index.

---

### custom_store_settings.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/20_result_offloading/custom_store_settings.py` from the repository root.

**Result:** A local inventory result was stored using the custom settings and the expiry example completed.

---

### payloads_on_disk.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/20_result_offloading/payloads_on_disk.py` from the repository root.

**Result:** The shipping manifest produced one index row and the temporary file example completed.

---

### delete_session_cascade.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/20_result_offloading/delete_session_cascade.py` from the repository root.

**Result:** The script stored tickets in two sessions and displayed an empty index for the deleted session.

---

### offload_tool_results.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Look up one part in a catalog that is too large for the transcript. Run `python cookbook/02_agents/20_result_offloading/offload_tool_results.py`.

**Result:** The stored message was shorter than the original. Searching the stored catalog returned warehouse C. Model replies were simulated. Ran twice in each of the development and demo environments.

---

### result_store.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Page through a report without calling a model. Run `python cookbook/02_agents/20_result_offloading/result_store.py`.

**Result:** Read 2,000 lines in five pages. The final live ID list was empty. No model was involved. Ran twice in each of the development and demo environments.

---

### where_results_live.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Trace one access log from a tool call to the stored payload. Run `python cookbook/02_agents/20_result_offloading/where_results_live.py`.

**Result:** Search found order 777. The recovered log matched the original and each of the three tables had one row. Model replies were simulated. Ran twice in each of the development and demo environments.

---

### custom_store_settings.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Set a smaller preview and expire inventory results. Run `python cookbook/02_agents/20_result_offloading/custom_store_settings.py`.

**Result:** The sweep removed the stored result and left no live IDs. Model replies were simulated. Ran twice in each of the development and demo environments.

---

### payloads_on_disk.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Store a shipping manifest on disk while keeping its index in SQLite. Run `python cookbook/02_agents/20_result_offloading/payloads_on_disk.py`.

**Result:** The search found the cold shipment. Both the index row and the file disappeared when the session was deleted. Model replies were simulated. Ran twice in each of the development and demo environments.

---

### postgres_layout.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Follow a roster from the PostgreSQL session to its stored file. Run `python cookbook/02_agents/20_result_offloading/postgres_layout.py`.

**Result:** Four runs against one disposable PostgreSQL 18 database found employee-1200 in sales working remotely. The session, index and file tables were empty at the end. Model replies were simulated. Ran twice in each of the development and demo environments.

---

### delete_session_cascade.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Delete one user's results while keeping another user's session. Run `python cookbook/02_agents/20_result_offloading/delete_session_cascade.py`.

**Result:** The wrong user left Alice’s data intact. Checking the original paths confirmed only her payload was removed after her own request. Model replies were simulated. Ran twice in each of the development and demo environments.

---

### focused_readback.py

**Status:** PASS

**Description:** Ran with the development Python and branch source, using a
temporary SQLite database and no network or model calls.

**Result:** Found both learning passages on the same JSON line, despite 25
repeated keywords in the first passage. Sync and async reads returned the relevant passage within an 80-character budget. The stored
payload remained byte-for-byte unchanged. The independent retrieval branch also
passed 115 offload and authorization tests.

---

Tested 2026-08-20 against `gpt-5.5` (OpenAIResponses), SQLite, with the worktree's Python (agno from this branch).

### offload_tool_results.py

**Status:** PASS

**Description:** An agent with `offload_tool_results=True` over SqliteDb whose `fetch_catalog` tool returns a 4,000-row, 146,300-character table. The agent was asked which warehouse SKU-00042 is in and how many rows the catalog has, and told to use `search_result` rather than re-fetching.

**Result:** The tool result was replaced in the transcript by a 920-character envelope (`lines="4000" size="142.9KB"`). The model called `search_result` with `^SKU-00042\b`, got one match (`42: SKU-00042 part-5 qty=21 warehouse=C`), and answered warehouse C and 4,000 rows. Both are correct (42 mod 5 = 2 selects C; the catalog is 4,000 lines). Per-call input tokens stayed under 1,000 on every turn, so the 143KB result never re-entered the context. Two consecutive runs gave identical results; no warnings, no traceback.

---

### result_store.py

**Status:** PASS

**Description:** `ResultStore` used directly, without an agent: offload a 2,000-line report with `threshold_chars=4000` and a 7-day TTL, read lines 1-5, search `station N$`, list the session's live ids, page through the whole payload, and delete the session's results.

**Result:** Stored 66,823 bytes, 2,000 lines as text. The first page returned lines 1-5 with `next_start_line: 6`. The search returned 20 matches, the cap, the first at line 4. `live_ids` listed the one result. Reading the whole payload took 5 pages of `read_result`. `delete_for_sessions` returned 1 and `live_ids` was empty afterwards. No warnings, no traceback.

---

Tested 2026-08-21 against `gpt-5.5` (OpenAIResponses), SQLite and PostgreSQL (pgvector container on 5532), with the branch's Python.

### where_results_live.py

**Status:** PASS

**Description:** One agent whose `read_access_log` tool returns 1,500 lines (87,223 characters), with a tool hook recording the size it sees. After the run the example opens the three places the result went: the stored session run, the `agno_tool_results` index row, and the AgentFS payload, then counts all three with plain SQL.

**Result:** The model found the one 500 (`GET /api/orders/777`) via `search_result`. The stored tool message and `RunOutput.tools[0].result` were the 1,315-character envelope; the tool hook saw all 87,223 characters. The index row showed `namespace=tool-results/where-results-live-ec946760`, `path=results/<run_id>/res_1f66b7d105.txt`, 87,223 bytes, 1,500 lines. `FileSystem(backend=db, namespace=...).read(path)` returned a payload identical to the tool output. SQL counts: 1 session row, 1 index row, 1 `agno_fs` row of 87,223 bytes. No warnings, no traceback.

---

### custom_store_settings.py

**Status:** PASS

**Description:** `ResultStore(threshold_chars=4000, preview_lines=3, preview_chars=200, ttl_seconds=3600)` on an agent whose tool returns an 11.6KB inventory; then the bound copy on `agent.result_store`, the index row's expiry, and a manual `sweep_expired` as if an hour had passed.

**Result:** The model answered 329 units of item-7 (verified: the sum over bins with `i % 53 == 7` is 329). The envelope previewed exactly three lines. `agent.result_store is settings` printed False with threshold 4000, ttl 3600 and the db bound; `expires_at - created_at` was 3600. The sweep with `now` one hour and a minute ahead removed 1 result and `live_ids` was empty afterwards. No warnings, no traceback.

---

### payloads_on_disk.py

**Status:** PASS

**Description:** `ResultStore(fs=FileSystem(backend=LocalFileSystem(root="tmp/offloaded_payloads")))` so payloads go to a local directory while the index stays on SQLite; lists the files, then deletes the session.

**Result:** The model answered 400 cold-storage rows (every third of 1,200). The index row pointed at `tool-results/payloads-on-disk-.../results/<run_id>/res_985546ab42.txt` and a 35,599-byte file appeared under `tmp/offloaded_payloads/tool-results%2fpayloads-on-disk-.../results/<run_id>/`. `delete_session` removed the index row and the file (`(no files)`). No warnings, no traceback.

---

### postgres_layout.py

**Status:** PASS

**Description:** The same agent against `PostgresDb(db_schema="ai")`; then SQL over `ai.agno_tool_results` and `fs.agno_fs`, the stored run via the db API, and the delete cascade.

**Result:** The model answered 75 remote sales employees (every 20th of 1,500). The index row appeared in `ai.agno_tool_results` and the payload row in `fs.agno_fs`, both with `namespace=tool-results/postgres-layout-4e329620` and the same path, 47,249 bytes, version 1. The stored tool message was 821 characters for a 47,249-character result. After `delete_session`, 0 payload rows were left in `fs.agno_fs`. No warnings, no traceback.

---

### delete_session_cascade.py

**Status:** PASS

**Description:** Two users (`alice`, `bob`) in two sessions; `delete_session` of alice's session first as bob, then as alice.

**Result:** Both runs answered 12 open P1 tickets (every 97th of 1,200). Before any delete each session had 1 index row and 1 payload. The delete as bob returned False and left alice's row and payload in place; the delete as alice returned True and removed both, while bob's stayed at 1 and 1. No warnings, no traceback.

---

### focused_readback.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/02_agents/20_result_offloading/focused_readback.py` twice per environment with a temporary SQLite database.

**Result:** Both search paths reported the same final passage containing AGENTIC. Each excerpt fit the 80-character budget. No provider calls.

---
