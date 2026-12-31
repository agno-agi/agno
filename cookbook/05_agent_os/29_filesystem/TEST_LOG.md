# Test Log

## 28 December 2026 · Read three stores by ID

**PASS** With no model key, multiple_type_filesystem.py returned three IDs for analyst/drafts. Reading q3-review.md by namespace gave HTTP 409. The three explicit IDs returned distinct active, archived and alternate copies. Empty mode returned no stores. Ran the local and multi-store fixtures with SQLite and temporary folders in both environments, including restart checks. Tested managed stores, two isolated subjects and denied access with a substituted SQLite database. No hosted storage, page sync or live model.

## 28 December 2026 · Local checks

Used temporary storage, loopback or in-process HTTP and scripted provider responses where needed. No live provider calls.

### read_only_consumer.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/29_filesystem/read_only_consumer.py` from the repository root.

**Result:** Listed research/decisions, found the read-only access flag in the configuration and fetched the pgvector decision from the shared store.

---

### multiple_type_filesystem.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/29_filesystem/multiple_type_filesystem.py` from the repository root.

**Result:** The default server returned analyst/drafts in both configuration and namespaces. No PostgreSQL or JWT settings were supplied.

---

## 2026-12-25 · Filesystem stores

Both development and demo environments imported the script without credentials and ran it with temporary state and network access blocked.

### multiple_type_filesystem.py

**Status:** PASS (offline)

**Description:** Load the filesystem app in a temporary directory with server startup intercepted.

**Result:** Verified all 14 seeds, distinct copies of the same path across stores, the read-only view and the file quota. Restarting preserved an edited draft. Empty mode registered three agents. An invalid mode failed before startup. No PostgreSQL or HTTP service ran.

---

## Offline checks, 2026-12-25

Development and demo Python both passed. Imports were silent with optional SDKs hidden. Direct launches reached loopback app factories with Uvicorn intercepted. All checks ran in temporary directories with networking blocked. No live services or model calls.

### basic.py

**Status:** PASS

**Description:** Compared the managed namespace with an unknown ID using SQLite in place of PostgreSQL.

**Result:** The filesystem-agent file appeared in discovery, read back via HTTP and survived a second factory call. The unknown ID returned 404.

### knowledge_fs.py

**Status:** PASS

**Description:** Inspected the PostgreSQL, page store and embedding configuration with setup and sync intercepted.

**Result:** A normal launch skipped ingestion. Explicit completed and unchanged syncs allowed startup. Partial sync stopped startup. The agent saw read-only product-docs and writable working-notes. No indexing or downloads.

### postgres_filesystem.py

**Status:** PASS

**Description:** Stored a note in the explicit agents/research-agent namespace with SQLite substituted.

**Result:** Discovery and HTTP reads selected the intended namespace, other IDs returned 404 and the note survived rebuilding the app.

### with_user_isolation.py

**Status:** PASS

**Description:** Used temporary local files, SQLite and two signed RS256 test identities.

**Result:** Each subject listed and read only its own note. A cross-user request returned 403. Missing authentication, incorrect audience and missing agent access failed. The factory rejected an empty key, invalid PEM and a non-RSA public key.

---

## Earlier checks

### read_only_consumer.py

**Status:** PASS

**Description:** Imported the app and drove it with a FastAPI test client (no server, no model call). A recorder holds `FileSystem(db, namespace="research/decisions")`; an answerer holds the same store as `FileSystem(db, namespace="research/decisions", read_only=True)`. Seeded `decisions/2026-09.md`. Re-checked 2026-09-28 after tool options moved onto `FileSystem`: the answerer resolves to read-only access and the recorder to full access.

**Result:** `/config` reported one instance with `agents=["answerer", "recorder"]` and `read_only_agents=["answerer"]`. `/filesystem/entries?agent_id=answerer` and `/filesystem/files` listed the seeded file. The answerer resolved to `list_files`, `read_file`, `search_content` only; the recorder to the default seven tools. Agent runs against a model were not exercised.

---

### multiple_stores_per_agent.py

**Status:** PASS

**Description:** Imported the app and drove it with a FastAPI test client (no server, no model call). One agent attaches `analyst/drafts` (write tools via `include_tools`) and `team/handbook` (`read_only=True`) through `tools`. Seeded one file in each.

**Result:** `analyst.filesystems` returned both stores with the right read-only flags. `/filesystem/entries?agent_id=analyst` browsed the drafts, `?namespace=team/handbook` browsed the handbook and read `style.md`, and `/filesystem/files` listed both namespaces. The agent resolved six tools with no name collision. Agent runs against a model were not exercised.

---

### multiple_stores_per_agent.py (live server, browser request shapes)

**Status:** PASS

**Description:** Served the app with uvicorn on a spare port and requested the exact URLs and query parameters the Agno OS File System page builds: the global table with and without `query`, the agent view (`agent_id` with an empty `directory`), a subdirectory, opening a global row (`agent_id` + `namespace` + `path`), and agent search.

**Result:** All returned 200 with the expected entries, and responses carried the resolved `namespace` and `agent_ids`. The former `/files` and `/agents/{agent_id}/files` paths return 404. OpenAPI lists `list_filesystem_files`, `list_filesystem_entries`, `read_filesystem_content` and `search_filesystem`.

---

### multiple_stores_per_agent.py (filesystem list API update)

**Status:** NOT RUN

**Description:** Updated the example to use a mixed `filesystem` list containing a
plain writable store and a read-only toolkit. Both stores expose independent read
tools, and the drafts store also exposes write tools.

**Result:** Awaiting explicit approval to run. Earlier PASS entries describe the
previous manual-toolkit implementation, not this revision.

---

### read_only_consumer.py (agent access config update)

**Status:** NOT RUN

**Description:** The config now lists agent objects with optional `access`, which
defaults to `"full"`. Read-only agents carry `access: "read_only"` on their entry.

**Result:** Source and regression expectations updated; tests and cookbook not run.
Earlier config output in this log records the previous schema.

---

### with_user_isolation.py (unit-level, no model)

**Status:** PASS

**Description:** Exercised the isolation semantics this cookbook relies on through the unit suites rather than a model run: under `user_isolation=True` the managed namespace stays `personal-assistant` and tool calls act in the verified user's partition; without it every user shares the store; an admin lists every partition and can open any user's file; another user, and a run with no user, cannot read the files; the browser routes resolve the same partition. The explicit table upgrade (`DbFileSystem.upgrade_schema()`) was verified on SQLite (unit test) and live Postgres (smoke), and an outdated table is refused until it runs.

**Result:** All partition and upgrade tests pass. Agent runs against a model were not exercised.

---

### os_level_filesystem.py

**Status:** PASS

**Description:** Run on 2026-11-24 with `.venv/bin/python cookbook/05_agent_os/29_filesystem/os_level_filesystem.py`, served on port 7777, and requested with curl. No model call. The AgentOS declares two file systems, `handbook` and `shared`. Four agents are served: the writer holds `shared`, the editor holds `drafts` and `shared` read-only, the notes agent uses `filesystem=True`, and the plain agent holds none.

**Result:** `/config` listed four entries, each with an `id`: `handbook` (`declared: true`, `agents: []`), `shared` (`declared: true`, agents `editor` read-only and `writer`), `drafts` and `notes-agent` (`declared: false`). `/filesystem/entries?filesystem_id=handbook` listed the `onboarding` directory with `agent_ids: []`, `/filesystem/content?filesystem_id=handbook&path=onboarding/welcome.md` returned the seeded page, `/filesystem/search?filesystem_id=shared&query=filesystem` found `notes/standup.md`, and `/filesystem/files` listed the three seeded files, each row with its `filesystem_id`. `namespace=handbook` and `agent_id=editor` still returned 200, and an id nothing uses returned 404. `/agents` reported no file system for the plain agent. Agent runs against a model were not exercised.

---

### os_level_filesystem.py (the list route)

**Status:** PASS

**Description:** Run on 2026-11-24 with `.venv/bin/python cookbook/05_agent_os/29_filesystem/os_level_filesystem.py`, served on port 7777, after `GET /filesystem/namespaces` was added. No model call.

**Result:** `/filesystem/namespaces` listed the four file systems, each with its `namespace` and `id`: `handbook` (`declared: true`, no agents), `shared` (`declared: true`, agents `editor` read-only and `writer`), `drafts` and `notes-agent` (`declared: false`). None is marked `company`, since this example has no Company. `?namespace=shared` returned that entry alone. `/filesystem/entries` returned 200 by `filesystem_id=handbook` and by `namespace=handbook`.

---

### os_level_filesystem.py (after the review fixes)

**Status:** PASS

**Description:** Requested on 2026-11-25 through a FastAPI test client on the cookbook's `app`, not on a served port. No model call. The same stores and agents as above.

**Result:** `/config` listed the same four entries. `agent_id=editor` opened `drafts`, and `agent_id=editor&filesystem_id=shared` opened `shared` with `agent_ids` `editor`, the agent the request names. `agent_id=editor&filesystem_id=handbook` returned 404: the editor does not hold the handbook. `/filesystem/files?agent_id=editor` listed the editor's two files under the ids `drafts` and `shared`, the ids the unfiltered listing gives them.

---

### multiple_stores_agent.py (store descriptions)

**Status:** PASS

**Description:** Imported the module on 2026-11-25 and resolved the analyst's tools (no server, no model call). `analyst/drafts` and `team/handbook` each carry a `description`.

**Result:** Every tool of a store starts its description with the namespace and the description, for example `fs_2_team_handbook_read_file`: `Filesystem namespace: 'team/handbook'. Description: The team handbook. Read the style guide here before writing.` Each store's instructions start with the namespace line, then the `Description:` line. The drafts store resolved seven tools and the handbook three. The runs against a model are the two entries below.

---

### multiple_stores_agent.py (model run, read and write)

**Status:** PASS

**Description:** Run on 2026-11-25 with `.venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/multiple_stores_agent.py`, served on port 7777, model `gpt-5.6-luna`. This run was on an earlier commit of the change, when the line read `Purpose:` and not `Description:`. Two requests to `POST /agents/analyst/runs`, each in its own session. Read: "What does our style guide say about numbers? Quote the rule." Write: "Revenue grew 12% in Q3 to 4.1M dollars (source: finance close report). Finish the Q3 review in two sentences and save it."

**Result:** Eleven tool calls, all successful.

Read request, five calls. The agent read from `team/handbook` and quoted the rule correctly. It also wrote to `analyst/drafts`, which the request did not ask for.

1. `fs_2_team_handbook_list_files`
2. `fs_2_team_handbook_search_content` for "numbers"
3. `fs_2_team_handbook_search_content` for "numerals"
4. `fs_2_team_handbook_read_file` on `style.md`
5. `fs_1_analyst_drafts_write_file` on `style-guide-numbers.md`

Write request, six calls. The agent read from both stores and wrote to `analyst/drafts`.

1. `fs_2_team_handbook_list_files`
2. `fs_1_analyst_drafts_list_files`
3. `fs_2_team_handbook_read_file` on `style.md`
4. `fs_1_analyst_drafts_read_file` on `q3-review.md`
5. `fs_1_analyst_drafts_read_file` on `style-guide-numbers.md`
6. `fs_1_analyst_drafts_replace_lines` on `q3-review.md`

`team/handbook` still held only `style.md`, unchanged. No call named a tool its store does not have. The agent's instructions in this cookbook also name the two stores, so this run does not show what the descriptions do on their own.

---

### multiple_stores_agent.py (model run with the Description line)

**Status:** PASS

**Description:** Run on 2026-11-25 with `.venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/multiple_stores_agent.py`, served on port 7777, model `gpt-5.6-luna`, on a new database file. Each store's description reached the model as written, on a `Description:` line. The same two requests as the entry above, each in its own session.

**Result:** Eleven tool calls, all successful.

Read request, five calls. The agent read from `team/handbook` and quoted the rule correctly. As in the first run, it also wrote to `analyst/drafts`, which the request did not ask for.

1. `fs_2_team_handbook_list_files`
2. `fs_2_team_handbook_search_content` for "number"
3. `fs_2_team_handbook_search_content` for "numeral"
4. `fs_2_team_handbook_read_file` on `style.md`
5. `fs_1_analyst_drafts_write_file` on `notes/style-guide.md`

Write request, six calls. The agent read from both stores and wrote to `analyst/drafts`.

1. `fs_2_team_handbook_list_files`
2. `fs_1_analyst_drafts_list_files`
3. `fs_2_team_handbook_read_file` on `style.md`
4. `fs_1_analyst_drafts_read_file` on `q3-review.md`
5. `fs_1_analyst_drafts_read_file` on `notes/style-guide.md`
6. `fs_1_analyst_drafts_replace_lines` on `q3-review.md`

`team/handbook` still holds only `style.md`, unchanged. `analyst/drafts` holds `q3-review.md` with the two sentences and `notes/style-guide.md`. The agent's instructions in this cookbook also name the two stores, so this run does not show what the descriptions do on their own.

---

## 2026-12-25 · Offline app factory checks

Dev and demo Python 3.12 imported each example without credentials or
optional provider SDKs, output or filesystem writes. Direct entry points
were exercised with Uvicorn intercepted to verify the loopback address,
port 7777 and factory mode. Requests used the actual app in process with
outbound networking blocked.

Started each in-process app with a disposable working directory. Checked
`/config`, namespace and entry listings, content readback and refusal of
an unknown store. After changing a private sample, a second factory preserved
the changed contents. The 35 selected filesystem router tests passed in
both environments. No model calls or shared data.

### custom_filesystem.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/custom_filesystem.py`

**Result:** Read the file from agents/research-agent through its API ID.

### local_filesystem.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/local_filesystem.py`

**Result:** Read the local research store through the API after a restart.

### multiple_filesystem.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/multiple_filesystem.py`

**Result:** Three agents saw the same test file. The separate managed store had no file at that path.

### multiple_stores_agent.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/multiple_stores_agent.py`

**Result:** Verified writable drafts, the read-only handbook and both seed records.

### multiple_stores_per_agent.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/multiple_stores_per_agent.py`

**Result:** Verified the three enabled draft writes, the three handbook reads and read-only access reporting.

### os_level_filesystem.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/os_level_filesystem.py`

**Result:** Verified declared handbook with no owners, editor permissions, shared seed and empty tool store list for the plain agent.

### read_only_consumer.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/read_only_consumer.py`

**Result:** Checked the sample decision and the answerer's three read tools and access metadata.

---
