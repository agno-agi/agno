# Context Cookbook Test Log

## 28 December 2026 · Seven sections

### Context provider examples

**Status:** PASS (offline)

**Description:** Check all 28 scripts in isolation and inspect the new chapter paths. Run the local examples and simulate external tools and model responses.

**Result:** All imports and pattern checks passed. Nine regression cases covered FAQ behavior and Slack posting controls. No provider request, account change or external publication occurred. See the section logs for setup-only checks and simulated services.

- [00_quickstart](00_quickstart/TEST_LOG.md)
- [01_local_sources](01_local_sources/TEST_LOG.md)
- [02_web_and_mcp](02_web_and_mcp/TEST_LOG.md)
- [03_slack](03_slack/TEST_LOG.md)
- [04_google_workspace](04_google_workspace/TEST_LOG.md)
- [05_wikis](05_wikis/TEST_LOG.md)
- [06_streaming](06_streaming/TEST_LOG.md)

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### 02_web_and_mcp/time_server.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/12_context/02_web_and_mcp/time_server.py` from the repository root.

**Result:** The local MCP session fixture exposed get_current_time directly to the agent. The Tokyo request reached it. A failed connection stopped before calling OpenAI. The uvx download was not tested.

---

### 02_web_and_mcp/exa_mcp.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/12_context/02_web_and_mcp/exa_mcp.py` from the repository root.

**Result:** The agent called query_web, the provider used web_search_exa and the parent received a summary. The session was closed.

---

### 02_web_and_mcp/parallel_mcp.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/12_context/02_web_and_mcp/parallel_mcp.py` from the repository root.

**Result:** The agent called query_web, the provider used web_search and the parent received a summary. The session was closed.

---

### 00_quickstart/faq.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/12_context/00_quickstart/faq.py` from the repository root.

**Result:** The query tool returned the local return policy, shipping information and the no-match reply in three separate runs.

---

## 2026-12-24 · Provider setup and optional writes

All 28 scripts imported without credentials in both the development and demo environments. A second pass with an invalid service-account path and no delegated user also passed. Imports produced no output and left the temporary working directory empty.

Network access was blocked. For 10, 15, 15a and 25, scripted model responses exercised actual local tools twice. Git and Notion setup, synchronization and publishing were simulated. The other rows cover agent configuration with response printing intercepted. No live provider, model, authentication, search or publishing behavior was tested.

| Script | Offline status | Observation |
|---|---|---|
| [00_quickstart/filesystem.py](00_quickstart/filesystem.py) | PASS | Configured a reader scoped to the cookbook folder. |
| [02_web_and_mcp/exa_search.py](02_web_and_mcp/exa_search.py) | PASS | Exposed `query_web` with Exa. |
| [02_web_and_mcp/parallel_search.py](02_web_and_mcp/parallel_search.py) | PASS | Exposed `query_web` with Parallel. |
| [03_slack/channel_summary.py](03_slack/channel_summary.py) | PASS | Exposed `query_slack` by default and `update_slack` only with a destination. |
| [03_slack/search_media.py](03_slack/search_media.py) | PASS | Configured read-only Gemini Slack tools with media enabled. |
| [04_google_workspace/drive_document.py](04_google_workspace/drive_document.py) | PASS | Configured a read-only Drive agent. |
| [03_slack/web_research.py](03_slack/web_research.py) | PASS | Combined `query_slack` and `query_web` without a writer. |
| [00_quickstart/faq.py](00_quickstart/faq.py) | PASS | Called `query_faq` through the agent and read the 30-day return policy. |
| [03_slack/engineering_briefing.py](03_slack/engineering_briefing.py) | PASS | Combined Slack, workspace and web readers. Verified the optional Slack writer. |
| [01_local_sources/project_workspace.py](01_local_sources/project_workspace.py) | PASS | Configured the Agno workspace reader. |
| [05_wikis/git_wiki.py](05_wikis/git_wiki.py) | PASS | Skipped without opt-in or credentials. With a simulated remote, wrote and read the onboarding page, then removed the clone directory. |
| [05_wikis/notion_wiki.py](05_wikis/notion_wiki.py) | PASS | Skipped without opt-in or credentials. Refused a populated mirror. Created and read a local page, checked a simulated Notion URL and removed the mirror. |
| [04_google_workspace/gmail_draft.py](04_google_workspace/gmail_draft.py) | PASS | Exposed the Gmail reader by default. The optional writer had only `create_draft_email`. |
| [04_google_workspace/calendar_event.py](04_google_workspace/calendar_event.py) | PASS | Exposed the Calendar reader by default. The optional writer had only `create_event`. |
| [04_google_workspace/daily_briefing.py](04_google_workspace/daily_briefing.py) | PASS | Checked that all three tasks expose only the Calendar, Drive and Gmail query tools. |
| [04_google_workspace/office_files.py](04_google_workspace/office_files.py) | PASS | Configured a read-only Drive agent. Office parsing remains untested. |
| [01_local_sources/restricted_writes.py](01_local_sources/restricted_writes.py) | PASS | Appended a row using `record_event`, then read it from the temporary SQLite database. |

## 2026-12-24 · Offline checks

The eight examples below ran twice from a temporary working directory with scripted OpenAI responses, simulated Exa tools and network access blocked. The agents called real Agno tools. The server checks used FastAPI TestClient with application startup and shutdown. Importing and running the examples left preexisting files at the former demo paths intact. All temporary workspaces were removed after each run.

Run the related provider checks from the repository root with the development environment active.

```bash
python -m pytest -q libs/agno/tests/unit/context/test_wiki_provider.py -k 'test_filesystem_backend or test_provider_ or test_wiki_update or test_web_backend'
```

All 27 selected tests passed. Live model behavior, public web access and connections from an external client remain unverified.

### 01_local_sources/database_read_write.py

**Status:** PASS (offline)

**Description:** Used the database provider to add a row through the writer and query the resulting contacts.

**Result:** Both Ada and Grace appeared. SQLite rejected a write attempt on the read-only connection.

---

### 02_web_and_mcp/release_research.py

**Status:** PASS (offline)

**Description:** Asked three providers for a guide, version lookup and web search.

**Result:** The tools read the local guide and SQLite rows and returned a simulated web result. The read-only connection rejected writes. The simulated MCP session closed after success and a forced failure.

---

### 05_wikis/filesystem_wiki.py

**Status:** PASS (offline)

**Description:** Ran update_wiki and query_wiki against the same temporary filesystem.

**Result:** The writer created runbooks/deploys.md and the reader returned the rollback instruction from that file.

---

### 05_wikis/web_ingestion.py

**Status:** PASS (offline)

**Description:** Used a simulated Exa fetch and the actual workspace tools.

**Result:** The writer saved the sample PEP summary and the reader retrieved it without web tools. The simulated session closed after success and a forced failure.

---

### 05_wikis/two_wikis.py

**Status:** PASS (offline)

**Description:** Queried the product facts and voice rules in one round.

**Result:** The two readers accessed separate files. Only the product wiki exposed an update tool.

---

### 06_streaming/wiki_events.py

**Status:** PASS (offline)

**Description:** Inspected the printed events for a scripted architecture question.

**Result:** The output showed query_wiki, then read_file, then the parent answer without repeating the reader’s response.

---

### 06_streaming/wiki_agent_os.py

**Status:** PASS (offline)

**Description:** Requested /config and posted a streaming run to /agents/wiki-assistant/runs.

**Result:** Both requests returned HTTP 200. The reader opened deployment.md and its read_file event identified the parent run.

---

### 06_streaming/multiple_wikis.py

**Status:** PASS (offline)

**Description:** Requested /config and posted a streaming run to /agents/platform-assistant/runs.

**Result:** Both requests returned HTTP 200. A single run produced query_arch and query_ops calls. Both nested read_file events referenced that run.

---

## Earlier runs before the temporary workspace changes

The following results used the demo environment and live OpenAI models.

## 2026-05-14

### 05_wikis/notion_wiki.py

**Status:** PASS

**Description:** `WikiContextProvider(backend=NotionDatabaseBackend(...))`
against a real Notion database ("Ashpreet Local Wiki"). Asks the agent to
file an Acme Corp call summary as `acme-corp.md` via `update_wiki`, then
reads it back via `query_wiki` and prints both the local mirror path and
the Notion page URL.

**Result:** Setup resolved the data source (`title_prop='Name'`) under the
new Notion API (2025-09-03). Write sub-agent listed/searched the empty
mirror, wrote `acme-corp.md` (247 chars), backend created the Notion page,
re-synced (375 bytes including frontmatter), and the commit summary agent
produced "Add acme-corp wiki page" (sha aeac80a2). Read sub-agent listed
files, opened `acme-corp.md`, and answered with the SSO-by-Q3 deadline
citing the page. Final block printed
`https://www.notion.so/360733793ba281bcb823f696fc714e7f` — round-trip
verified.

---

## 2026-04-28

### 05_wikis/web_ingestion.py

**Status:** PASS

**Description:** `WikiContextProvider(backend=FileSystemBackend(...), web=ExaMCPBackend())`.
Asks the agent to ingest CPython's release schedule (PEP 602 / python.org)
into `papers/cpython-release-cycle.md` via `update_wiki`, then read it
back via `query_wiki`.

**Result:** Write sub-agent called the Exa MCP `web_search` + `web_fetch`
tools, digested the source into a markdown page (2349 bytes), and filed it
under `papers/`. Read sub-agent answered the follow-up citing the page.
Direct filesystem assertion confirmed at least one page under `papers/`.

---

### 05_wikis/two_wikis.py

**Status:** PASS

**Description:** Two `WikiContextProvider` instances composed on one agent:
`company_knowledge` (full read+write, FileSystemBackend) and `company_voice`
(read-only via `write=False`, FileSystemBackend pre-seeded with X +
LinkedIn voice rules).

**Result:** Outer agent surface contained exactly three tools:
`query_company_knowledge`, `update_company_knowledge`, `query_company_voice`
— no `update_company_voice`. Agent called `query_company_voice` first,
then drafted a LinkedIn post that followed the seeded voice rules
(hook → proof → takeaway, plain prose, concrete example). Final
assertion confirmed the absent update tool.

---

### 05_wikis/filesystem_wiki.py

**Status:** PASS

**Description:** `WikiContextProvider(backend=FileSystemBackend(...))` rooted
at a fresh `demo-wiki/` directory. Asks the agent to add
`docs/deploys.md` via `update_wiki`, then reads it back via
`query_wiki`.

**Result:** Write sub-agent created `docs/deploys.md` with the
requested Prerequisites / Steps / Rollback sections; read sub-agent
listed the wiki, opened the new file, and answered the question
citing the file path. Direct filesystem assertion confirmed the
file landed on disk (493 bytes).

---

### 05_wikis/git_wiki.py

**Status:** Skipped (no `WIKI_REPO_URL` / `WIKI_GITHUB_TOKEN` available locally)

**Description:** `WikiContextProvider(backend=GitBackend(...))` against
a real GitHub repo. After the write sub-agent returns, the backend
stages, commits with an LLM-summarised one-line message, rebases
onto the remote, and pushes. PAT auth.

**Result:** Without the env vars set, the cookbook prints the opt-in
hint and exits cleanly — no side effects. Token scrubbing and
re-clone safety are covered by the unit tests.

---

## 2026-04-27

### 03_slack/engineering_briefing.py

**Status:** Smoke-only (live Slack + Parallel credentials not
exercised locally)

**Description:** Three-provider engineering briefing demo. Slack
topics are matched against the local Agno workspace and enriched with
Parallel web search.

**Result:** `py_compile` passed; targeted Ruff passed. Import smoke
with dummy `OPENAI_API_KEY`, `PARALLEL_API_KEY`, and
`SLACK_BOT_TOKEN` confirmed the outer agent exposes `query_slack`,
`update_slack`, `query_agno`, and `query_web`; Slack exposes
bot-token-compatible reads in CLI while adding `search_workspace` only
when Slack interface metadata provides an action token.

---

## 2026-04-22

### 00_quickstart/filesystem.py

**Status:** PASS

**Description:** `FilesystemContextProvider` rooted at the cookbook
directory; agent walks the directory to explain agno.context setup.

**Result:** Agent called `query_cookbooks`, read the README and the
custom-provider example, laid out the minimal setup steps, and cited
the files it pulled from.

---

### 02_web_and_mcp/exa_search.py

**Status:** Smoke-only (no EXA_API_KEY available locally)

**Description:** `WebContextProvider(backend=ExaBackend())`.

**Result:** Without a key, `web.status()` returns
`Status(ok=False, detail='EXA_API_KEY not set')` — clean, no crash.
`get_tools()` returns `[query_web]` as expected.

---

### 02_web_and_mcp/exa_mcp.py

**Status:** PASS

**Description:** `WebContextProvider(backend=ExaMCPBackend())` —
keyless endpoint at `https://mcp.exa.ai/mcp`. Exercises the
backend's `asetup` / `aclose` lifecycle forwarded through the
provider.

**Result:** Provider connected, status reported `mcp.exa.ai
(keyless)`, agent answered a CPython-release question and cited
python.org URLs; session closed cleanly.

---

### 02_web_and_mcp/parallel_search.py

**Status:** Smoke-only (no PARALLEL_API_KEY available locally)

**Description:** `WebContextProvider(backend=ParallelBackend())`.

**Result:** Without a key, `web.status()` returns
`Status(ok=False, detail='PARALLEL_API_KEY not set')` — clean.
`get_tools()` returns `[query_web]`.

---

### 01_local_sources/database_read_write.py

**Status:** PASS

**Description:** `DatabaseContextProvider` against a freshly-seeded
SQLite file. Writes "Grace Hopper" via `update_contacts`, then reads
every contact back via `query_contacts`, then verifies at the SQL
level.

**Result:** Write tool inserted the new contact; read tool returned
both rows; direct SQL check passed.

---

### 03_slack/channel_summary.py

**Status:** PASS (read path); write path not E2E tested to avoid
posting to a real workspace — unit test covers routing.

**Description:** `SlackContextProvider` against a real Slack
workspace. Default surface is `query_slack` + `update_slack`, with
separate read and write sub-agents. Cookbook runs the read prompt
always; opts into posting only when `SLACK_WRITE_CHANNEL` is set.

**Result:** Read sub-agent authenticated with the bot token, called
`list_channels`, returned the workspace's public channels with
purposes. Without `SLACK_WRITE_CHANNEL` set the cookbook prints the
opt-in hint and exits — no side effects.

---

### 02_web_and_mcp/time_server.py

**Status:** PASS

**Description:** `MCPContextProvider` against `uvx mcp-server-time`
(stdio). Exercises `asetup` / `aclose` bracketing and
`mode=ContextMode.tools` (flat tools on the caller).

**Result:** `asetup()` connected; `astatus()` reported
`mcp: time (2 tools)`; agent called `get_current_time(Asia/Tokyo)`
correctly; `aclose()` closed cleanly.

---

### 04_google_workspace/drive_document.py

**Status:** PASS

**Description:** `GoogleDriveContextProvider` against a real service
account. Exercises `AllDrivesGoogleDriveTools` for shared-folder /
Shared-Drive coverage.

**Result:** Auth + search ran end-to-end. The SA had no docs in the
test workspace; agent reported "none visible" correctly.

---

### 02_web_and_mcp/release_research.py

**Status:** PASS

**Description:** fs + web (Exa MCP, keyless) + db composed on one
agent. Only the web provider needs `asetup` / `aclose`; the
cookbook brackets just that one, showing the selective-lifecycle
pattern.

**Result:** Agent fanned out `query_cookbooks` and `query_releases`
in one turn and answered both sub-questions.

Earlier run (before the switch) caught + fixed a real bug: the
cookbook originally used `sqlite:///:memory:`, which creates a
per-connection DB — the SQL sub-agent opened its own connection
and saw an empty database. Switched to a temp-file SQLite DB.

---

### 00_quickstart/faq.py

**Status:** PASS

**Description:** Subclass `ContextProvider` in-place (in-memory FAQ
dict).

**Result:** Agent called `query_faq`, got the return-policy entry,
and answered the user's question.

---

### 12_workspace.py

**Status:** Smoke-only (no OPENAI_API_KEY available locally)

**Description:** `WorkspaceContextProvider` rooted at the repository.
It wraps the read-only `Workspace` toolkit so project searches skip
virtualenvs, dependency folders, build outputs, caches, and agent
scratch directories by default.

**Result:** Imported the cookbook with
`PYTHONPATH=libs/agno .venvs/demo/bin/python` to verify construction.
Unit tests cover the provider surface and exclude behavior for
`.context` and `.venvs`.

---
