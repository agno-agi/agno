# Test Log

### direct_invocation.py

**Status:** PASS

**Description:** Ran `cookbook/91_tools/direct_invocation.py` without a model or provider key.

**Result:** Both calls to the decorated function printed the London forecast. Both toolkit implementations returned the same temperature dictionary.

---

### nano_banana_tools.py (Nano Banana 3 default, reference images)

**Status:** PASS

**Description:** Ran all four agents against the live Gemini API with the new
`gemini-nano-banana-3` default. Example 4 attaches a public photo to the run;
the tool receives it through the injected `images` parameter and sends it to
Gemini alongside the prompt.

**Result:** Text-to-image generation saved `generated_image.png`. The
reference-image run saved `banana_scene.png`, which keeps the source photo's
composition and restyles it as requested, confirming the image reached the
model.

---

### sixtydb_tools.py

**Status:** PASS (local HTTP and cookbook checks); live agent run pending

**Description:** Discover a workspace voice when `SIXTYDB_VOICE_ID` is unset,
generate a WAV artifact, and save audio under `tmp/` with an explicit result
message. Set `SIXTYDB_API_KEY` and the credentials for the agent's model.

**Result:** `pytest libs/agno/tests/unit/tools/test_sixtydb.py` covers real
loopback HTTP requests, top-level and `backendResponse` JSON audio, WAV
validation, rejection of unsupported response shapes, error diagnostics,
and the actual cookbook through `runpy`. The cookbook checks substitute only
the LLM response and verify voice discovery, output bytes and the no-audio
message. These do not verify an LLM-driven conversation or live synthesis;
those require service and model credentials.

---

### atomic_mail_tools.py (AtomicMailTools + workflow)

**Status:** PASS

**Description:** Deterministic (no-LLM) Agno workflow exercising `AtomicMailTools` end to end against the live AtomicMail API: register (autonomous proof-of-work signup) -> read inbox (JMAP `Email/query` + `Email/get`) -> send email (`Email/set` + `EmailSubmission/set`). Username and recipient are supplied via `additional_data`/env so the committed example hardcodes no address.

**Result:** 18 unit tests pass (`pytest libs/agno/tests/unit/tools/test_atomic_mail.py`). Live run registered `agno-818723@atomicmail.ai`, listed the inbox, and delivered an email (verified received by the recipient). A real-workflow bug was found and fixed: `send_email` used the capability JWT's bare `inboxId` local-part as the From address, which JMAP rejects with `forbiddenFrom` ("From address is malformed"). Fix derives the full `<inboxId>@<allowedFromDomain>` address from the capability JWT, prefers that live-derived address over any stale stored credential, and adds the required `identityId` to `EmailSubmission/set`. Added a regression test asserting the wire-level From address and identityId. Note: proof-of-work solve time is dynamic (observed 4s-160s depending on server-set difficulty).
### smallest_tools.py (switch to Gemini for audio-input support)

**Status:** PASS

**Description:** Switched `audio_agent` and `pro_audio_agent` from `OpenAIResponses(id="gpt-5.5")` to `Gemini(id="gemini-pro-latest")` so the agent actually receives the audio a tool call generates, instead of it being silently dropped with an "audio input unsupported" warning.

**Result:** Ran both agents end-to-end. No warning logged; each agent's response accurately described the audio it generated, confirming Gemini received the audio content.

---

### file_generation_tools.py (generate_code_file)

**Status:** PASS

**Description:** Added `generate_code_file` to `FileGenerationTools` so agents can emit source code as downloadable file artifacts for any language (Python, JS, TS, Go, Rust, Java, etc.). The tool maps a `language` (or the filename extension) to a file extension and a valid MIME type, falling back to `text/plain` for languages without a dedicated allowlisted MIME type. Added `example_code_generation()` to the cookbook (Python + TypeScript) and wired it into `__main__`.

**Result:** Unit tests pass (`pytest libs/agno/tests/unit/tools/test_file_generation.py` — 45 passed, 2 skipped) covering Python (`.py`, `text/x-python`), TypeScript fallback (`.ts`, `text/plain`), unknown-language default (`.txt`), extension inference from filename, alias resolution (`py`/`c++`/`c#`/`bash`/`golang`), and the `enable_code_generation` toggle. Standalone check confirmed `File` artifacts construct without raising (MIME type stays within `File.valid_mime_types()`) and content round-trips for python/typescript/go/rust. Live agent run not executed (no OpenAI credentials / demo venv in this environment).

---

### tenki_tools.py

**Status:** PASS

**Description:** Adds a Tenki-backed coding agent cookbook plus `TenkiTools` coverage for sync and native async command execution, persistent session reuse, SDK-managed workspace selection with optional explicit overrides, bounded sandbox ownership, cross-instance concurrent creation, bounded command collection and file reads, non-mutating status reporting, paused/terminated/missing sandbox recovery, safe filesystem paths, working-directory state, per-function registration flags, an `all` master switch, enabled-tool-aware instructions, and confirmation-gated termination.

**Result:** All 60 focused Tenki unit tests and a 256-test toolkit/function/approval/workspace regression set passed. Review regressions verify that Python code can import files from the session working directory and that command timeouts retain a dedicated process-group supervisor until descendant cleanup is complete, preventing PGID recycling while terminating SIGTERM-ignoring orphans. The runner also returns a flushed, bounded JSON result when either or both process-group signals fail. Disabled tools are omitted from generated instructions, and `all=True` enables every sync and async tool while keeping sandbox termination confirmation-gated. Additional regressions verify that reconciliation tolerates replica visibility delays and cleanup failures, failed non-retryable resumes replace owned sandboxes while retryable failures preserve them, missing-session detection does not swallow unrelated `KeyError` exceptions, pinned toolkit configuration remains immutable, and file deletion cannot strand the current working directory by removing an ancestor. Auto-created sandboxes now always retain a bounded lifetime, every public tool has an `enable_*` registration flag, and bounded file reads avoid the `stat()`/stream race. Earlier allocation, concurrency, output-bounding, status, filesystem, and sync/async parity regressions continue to pass. A clean Python 3.12 environment installed the local `agno[tenki,sqlite]` extra and initialized the cookbook with `tenki==0.5.1`, a stable session ID, SQLite session storage, and confirmation-gated termination. The separate `agno[tenki,memori]` compatibility environment resolved `tenki==0.5.1`, `memori==3.3.6`, and `protobuf==5.29.6`; a no-install resolution of the full `agno[tools]` aggregate resolved all 325 packages with Tenki re-enabled. `./scripts/format.sh` and `./scripts/validate.sh` passed, including Ruff and mypy. The live cookbook was not rerun for this review because Tenki and model credentials were unavailable to the test process; the previous live validation created `/home/tenki/fibonacci.txt`, returned `[0, 1, 1, 2, 3, 5, 8, 13, 21, 34]`, reported the correct sum of `88`, and terminated the sandbox successfully.

---

### file_tools.py (Examples 6-8: exclude_patterns)

**Status:** PASS

**Description:** Added three new examples (6-8) to the existing FileTools cookbook demonstrating the `exclude_patterns` parameter from PR #7618. Example 6 uses the default exclusion list (hides `.venv`, `.git`, `__pycache__`, etc.); Example 7 subtracts `.venv` from `DEFAULT_EXCLUDE_PATTERNS` so the agent can inspect installed packages while still filtering noise; Example 8 uses `exclude_patterns=[]` for full visibility. A `setup_exclusion_sandbox()` helper creates a deterministic fixture (real source + stub `.venv/lib/python3.12/site-packages/requests/` + `.git/HEAD`) so Examples 6-8 are reproducible. New examples use `model=OpenAIResponses(id="gpt-5.4")` per project convention.

**Result:** Ran the three new agents end-to-end with `PYTHONPATH=/Users/coolm/Developer/agno-pr-7618/libs/agno timeout 120 .venvs/demo/bin/python cookbook/91_tools/file_tools.py` (PYTHONPATH needed because the demo venv's editable install resolves to main, but the PR's new `DEFAULT_EXCLUDE_PATTERNS` export lives on the PR branch). Default agent returned only `README.md` and `main.py`; the `.venv`-allowed agent read `__version__ = '2.31.0'` from `.venv/lib/python3.12/site-packages/requests/__init__.py`; the no-exclusions agent listed `.git/HEAD` and every `.venv` file. Module import also verified under importlib — all three agents wire up with the expected `exclude_patterns` lengths (47, 46, 0).

---

### file_tools.py (Example 9: directory-scoped list_files)

**Status:** PASS

**Description:** Added Example 9 demonstrating the optional `directory` argument on `list_files`, backed by a `setup_subdir_sandbox()` fixture (`root_notes.txt` plus a `reports/` subdir with `q1.csv`, `q2.csv`, `summary.md`). Example 1's prompt was made concrete ("List three leading LLM providers and save the list to 'llm_providers.txt'") so the agent saves a file and creates the shared `tmp/file` base_dir that the read-only Example 2 then lists. `list_files` now falls back to `base_dir` when `directory` is empty, matching the `if directory:` guard `search_content` uses. New example uses `model=OpenAIResponses(id="gpt-5.4")` to match Examples 6-8. `ruff format` also reflowed `file_generation_tools.py` and `cookbook/scripts/cookbook_runner.py`.

**Result:** All nine examples run clean end-to-end; the directory-scoped agent calls `list_files(directory="reports")` and returns only the `reports/` files. 24 filetools unit tests pass; `ruff format`, `ruff check`, and mypy clean.

---

### docling_tools/run.py

**Status:** PASS

**Description:** Refactored the original single-file Docling cookbook into a modular folder (`docling_tools/`) with separate files for shared paths, basic conversion examples, and OCR examples. Added PPTX and image conversion examples using static resources (`ai_presentation.pptx` and `restaurant_invoice.png`).

**Result:** Syntax validation passed for `paths.py`, `basic_examples.py`, `ocr_example.py`, and `run.py` using `python -m py_compile`. Re-ran Docling unit tests with `pytest libs/agno/tests/unit/tools/test_docling.py -q` and all 24 tests passed. Full cookbook runtime execution was not performed because agent model credentials are required.

---

### gitlab_tools.py

**Status:** PASS

**Description:** Added GitLab toolkit example and validated sync + async GitLab toolkit behavior with mocked unit tests and live GitLab API checks using a real project (`SalimELMARDI/agno-gitlab-tools-test`).

**Result:** Ran `pytest libs/agno/tests/unit/tools/test_gitlab.py -q` and all 18 tests passed, including async methods, internal async client handling coverage, and `enable_*` tool-toggle coverage (with `enable_get_projects` as the canonical project-read toggle). Also ran `ruff check` for changed files and both validation scripts (`libs/agno/scripts/validate.bat`, `libs/agno_infra/scripts/validate.bat`) with no issues. Live toolkit checks passed for `get_project`, `list_issues`, and `list_merge_requests` against `SalimELMARDI/agno-gitlab-tools-test`. Negative live check also passed: `get_project('wrong-group/wrong-project')` returned expected JSON error (`404 Project Not Found`). The cookbook agent runtime file was not executed because it requires model credentials.

---

### antigravity_tools.py

**Status:** PENDING

**Description:** Gemini-driven Agno agent delegates a research sub-task to an Antigravity sandbox via `AntigravityTools.run_antigravity_task`. The toolkit POSTs to the Gemini Agents API `/interactions` endpoint, caches `environment_id` in `agent.session_state` so the sandbox persists across calls in non-streaming mode, and returns the final text response.

**Result:** Unit tests pass covering session-state caching, env-id reuse on subsequent calls, HTTP error surfacing, custom-agent creation, and the delete endpoint. Live cookbook run with a partner Gemini API key remains the gating verification before merge.

---

### antigravity_agents_crud_tools.py

**Status:** PENDING

**Description:** Gemini-driven Agno agent drives the full Agents API lifecycle via `AntigravityTools` — `create_custom_antigravity_agent`, `run_custom_antigravity_agent`, then `delete_antigravity_agent`. Toolkit also exposes `get_custom_antigravity_agent`, `update_custom_antigravity_agent`, `list_antigravity_agents`, and `list_antigravity_agent_versions` for full CRUD coverage of `/v1beta/agents`.

**Result:** Unit tests pass. Live cookbook run with a partner Gemini API key remains the gating verification.

---

### antigravity_directory_tools.py

**Status:** PENDING

**Description:** `AntigravityTools(agent_directory=...)` parses a local agent folder (`agent.yaml` + `AGENTS.md` + `workspace/` + `skills/`), registers it via POST /agents (idempotent), and routes subsequent `run_antigravity_task` calls at the named agent. Re-uses the `example_agent/` folder from `cookbook/frameworks/antigravity/`.

**Result:** Unit tests pass for the new constructor path (register=False parse-only, register=True POSTs, 409 = success, agent= / default_sources= conflict validation, required-key validation, run_antigravity_task routes at the named agent post-load). Live cookbook awaiting partner key.

---

### antigravity_snapshot_tools.py

**Status:** PENDING

**Description:** Gemini-driven Agno agent runs `run_antigravity_task` to write a few files in the sandbox, then calls `download_antigravity_environment_snapshot` with `environment_id="current"` to resolve the env id from `agent.session_state` and save the resulting tar to disk. Demonstrates the full sandbox-write → archive flow through tool calls.

**Result:** Unit tests pass covering snapshot URL construction, byte-for-byte write to disk, "current" resolution from session_state, and the no-cached-env error path. Live cookbook awaiting partner key.

---

### tavily_tools_advanced.py

**Status:** PASS

**Description:** Runs two agents with advanced Tavily search parameters against the live API: domain-restricted research (include_domains=["arxiv.org", "github.com"], exclude_domains=["reddit.com"], time_range="month", country="united states") and recent news scoped by day count (topic="news", days=3). Request payloads were additionally verified at the wire level: configured parameters present in every request, unset parameters omitted (the {query, search_depth, include_answer, max_results} baseline is unchanged when nothing is configured).

**Result:** Both examples completed without errors. Domain-restricted search returned arxiv-sourced MoE papers, and the news agent returned items from the last few days. Note: answer text is model-composed; the domain restriction applies to the search results feeding it.

---

### neo4j_tools.py

**Status:** PASS

**Description:** Moved off `o3-mini` to `OpenAIResponses(id="gpt-5.6-sol")`. Ran against Neo4j 5 in Docker on `bolt://localhost:7687`.

**Result:** The agent calls `get_schema` and `run_cypher_query` and describes the schema.

---

### openai_image_tools.py

**Status:** PASS

**Description:** Replaces `dalle_tools.py`, since `DalleTools` is deprecated. Uses `OpenAITools` with only image generation enabled: the default model, a `1536x1024` high-quality image, and `image_n=2`. Ran against the live OpenAI API with `gpt-image-2`.

**Result:** All three agents called `generate_image`. The script saved `tmp/nature_0.png`, `tmp/apple_0.png` and `tmp/apple_1.png` from the returned image bytes.

---
