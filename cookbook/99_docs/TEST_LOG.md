# Documentation guide runs

## 28 December 2026 · Image gallery path compatibility

**PASS** All 109 documentation index tests passed, including 12 combinations of the four helper modules and their three former directory names. The public gallery entry point remains run.py.

## 28 December 2026 · Resolve agent execution paths

**PASS** Verified all 36 prior paths for 18 moved scripts, compared the ordered page list and each page’s target set after remapping, and checked regeneration against the pinned snapshot. The focused suite passed 181 tests.

## 28 December 2026 · Team roster paths

**PASS** Both historical Agents paths for the callable team roster resolve to [callable_members.py](../03_teams/02_tools/callable_members.py). The pinned index changed only for Team Callable Members and Building Teams. The generator and Agents tests passed.

## 28 December 2026 · Offline guide runs

**PASS** [Supplier review](tutorials/deep_research/review.py) combined a 30% margin and 84% on-time delivery. [Session migration](reference/migrations.py) kept both drafts in order in memory. Both outcomes have regression tests. The 139 guide, index and runner tests passed.

In both Python environments, 32 human review cases and the coding, knowledge and data tutorial fixtures passed. Scripted responses covered per-run schemas, context tool registration, model selection, reasoning options, profile isolation, state replacement, a team run and an order lookup. The blog workflow used one release fixture and one model response across two runs. The media job example inspected local status records only. No live providers, messaging services or media generation were exercised.

## 28 December 2026 · AgentOS guide paths

**PASS** Verified that 53 moved public scripts retained identical contents and resolve through their previous paths. The only changes in the generated index were paths on 80 lines. All 175 Python files imported in both interpreters in temporary directories.

## 28 December 2026 · Guide navigation

**PASS** All 15 guide folders appear on the landing page. Each of the 173 public guide scripts is listed in the index and its own README, with a test log in the same folder. Checked all 3,796 local script references in the pinned index. They resolve to 2,220 distinct scripts across the cookbook. The 16 historical links target older revisions and were counted separately.

## 28 December 2026 · Guide imports

**PASS** All 175 Python files, including the package initializer, imported in both environments in temporary directories without credentials or network access. Initial imports failed on optional Telegram, Slack and A2A packages. The revised examples load those dependencies when constructing the relevant app. All 174 non-initializer scripts passed the pattern check.

## 28 December 2026 · Setup and local AgentOS

**PASS** [Setup](sdk/setup/TEST_LOG.md) and [Agno Assist](../05_agent_os/00_quickstart/TEST_LOG.md) passed offline checks in both interpreters. The pinned index resolves both guide routes and changed only their two lines. Earlier test results below refer to the implementations at the time.

## 28 December 2026 · Integration and framework aliases

**PASS** The 33 original Python paths in the affected main folders and all 37 Python paths under the two prior draft chapters resolved to local files. The pinned index check and generator tests passed.

## 28 December 2026 · AgentOS comparison

**PASS** The pinned generator check passed. Both framework pages resolve to the consolidated AgentOS examples. Historical launcher paths have file mappings.

## 28 December 2026 · Scenario provider folder

**PASS** The pinned index check and generator tests passed. Both Scenario guide pages link to the moved vegetarian recipe. The old source path resolves through the file map.

## 28 December 2026 · Parallel script paths

**PASS** Checked the pinned index. Nine former numbered Parallel scripts now point to their corresponding research, monitor and server examples. The original documentation pages are unchanged.

## 28 December 2026 · URL elicitation

**PASS** The pinned index check passed with six exact moves to [URL elicitation](../91_tools/mcp/url_elicitation/) and updated links on the MCP overview.

## 28 December 2026 · Toolkit hooks

**PASS** The pinned documentation check resolved all four toolkit-hook pages to the two updated examples, including both former nested filenames.

## 28 December 2026 · Tools catalog paths

**PASS** Checked the generated index against its pinned documentation revision after mapping 171 old tool paths. The MCP overview now links to the isolated filesystem example. The related guides and their tests use the new section paths directly.

## OpenAI model examples · 28 December 2026

**PASS** — The pinned index resolved the former Chat paths to the new agent, audio, Responses and compatible endpoint examples. Checked that exact aliases for the first request and service tier apply only when the original script is absent. The old reasoning example still resolves directly to the current constraints lesson.

### Documentation path moves · 27 December 2026

**Status:** PASS (offline)

**Description:** Ran the 79 tests in `cookbook/scripts/tests/test_generate_docs_index.py` and regenerated the pinned documentation index in check mode.

**Result:** All 115 file and 61 folder destinations resolved. The generator kept the same index and reported the same link counts after the move to [moves.json](moves.json). The tests cover a renamed lesson inside a moved folder, a nested folder and an original script that still exists.

---

### Multimodal, model and access guides · 25 December 2026

**Status:** PASS offline

**Description:** Regenerated `cookbook/99_docs/INDEX.md`, ran `python cookbook/scripts/generate_docs_index.py --docs-repo ../agno-docs --check` and ran the 66 documentation index tests in development Python.

**Result:** Added 40 associations across 19 guides, including 11 previously unlinked pages. The expanded Gemini Interactions list retained both earlier scripts when one was linked inline. Atla now points to a local SQLite tracing alternative. The changelog points to a temporary Workspace exercise. All 6,823 local links resolved. The checks cover the pinned documentation and local files only.

---

### Multimodal generation guides · 25 December 2026

**Status:** PASS offline

**Description:** Regenerated `cookbook/99_docs/INDEX.md` and ran `python cookbook/scripts/generate_docs_index.py --docs-repo ../agno-docs --check`, 62 index tests and a local link check.

**Result:** The ModelsLab and Replicate video guides and the OpenAI image guide now link to their existing toolkit scripts. All 6,772 local links resolved. The media examples used simulated responses. No media was generated.

---

### Toolkit configuration and voice selection · 25 December 2026

**Status:** PASS offline

**Description:** Regenerated `cookbook/99_docs/INDEX.md` and ran `python cookbook/scripts/generate_docs_index.py --docs-repo ../agno-docs --check`, 62 index tests and a local link check.

**Result:** All checks passed. The index now covers six more toolkit guides. Azure OpenAI, Nebius and DesiVocal inspect legacy settings. OpenCV and EVM show available tools and permissions. Cartesia uses an existing voice. All 6,740 local links resolved. Service access, camera capture and transactions were outside these checks.

---

### Agent follow-ups and AgentOS MCP · 25 December 2026

**Status:** PASS offline

**Description:** Regenerated `cookbook/99_docs/INDEX.md` and ran `python cookbook/scripts/generate_docs_index.py --docs-repo ../agno-docs --check`, all 62 index tests and a local link check.

**Result:** All tests passed and 6,711 local links resolved. The two guides gained seven related scripts for domain-specific suggestions, MCP approvals, authentication and tasks. All earlier associations remain. The check covers paths and associations. It does not exercise live services.

---

### Team sessions, tool approvals and runtime guides · 25 December 2026

**Status:** PASS offline

**Description:** Regenerated the index, ran `python cookbook/scripts/generate_docs_index.py --docs-repo ../agno-docs --check` against the pinned tree and ran the 62 index tests. Checked links in the cookbook.

**Result:** All tests passed and all 6,664 local links resolved. The index adds 46 guides and 65 associations, including 15 scripts for MCP forms and calendar links. Related guides can show a smaller example of one step in a larger application. This check covers local paths and associations. Live integrations and published pages were outside the run.

---

### AgentOS, CompanyOS, history and learning · 25 December 2026

**Status:** PASS offline

**Description:** Ran `python cookbook/scripts/generate_docs_index.py --docs-repo ../agno-docs --check` against the pinned documentation tree and `python -m pytest cookbook/scripts/tests/test_generate_docs_index.py`. Compared each link target before and after showing folders for repeated filenames.

**Result:** All 62 index tests passed. The index gained 26 guides and 32 source associations. All 3,270 indexed pages kept the same link targets after disambiguating filenames on 20 rows. The local guide proposals reproduced the same associations without new fallback entries. No published documentation or full site build was checked.

---

### Integrations, agents, models, tools and clients · 25 December 2026

**Status:** PASS (offline)

**Description:** Compared the index at documentation revision `d523a641af` with the index from a temporary copy containing the proposed changes. Checked 32 revised pages for new unresolved links.

**Result:** Added 24 guides and 25 links. Both indexes resolved 3,128 pages to 2,127 distinct paths. All 1,788 primary examples matched their sources. The updated pages supplied all new associations directly. All seven new internal references resolved. The full site build remains unverified.

---

### Agent examples, Discord, evaluations and AgentOS reference · 25 December 2026

**Status:** PASS (offline)

**Description:** Compared the index at documentation revision `d523a641af` with the index from a temporary copy including the proposed changes. Checked 57 revised pages for new unresolved links.

**Result:** Added 15 guides and 23 links. Both indexes resolved 3,104 pages to 2,112 distinct paths. All 1,788 primary examples matched their sources. The proposals supplied all new links directly and introduced no unresolved internal references. The full site build remains unverified.

---

### Tutorials, context, files, compression and run control · 25 December 2026

**Status:** PASS (offline)

**Description:** Compared the index at documentation revision `d523a641af` with a temporary copy containing the proposed updates. Checked links and headings across the 46 revised pages.

**Result:** Added 14 guides and 20 links. Both indexes resolved 3,089 pages to 2,103 distinct paths. The proposed pages declared every link directly. All 1,788 primary examples matched their sources. No new unresolved internal references appeared. The full site build remains unverified.

---

### Models, reasoning, Knowledge, teams and workflows · 25 December 2026

**Status:** PASS (offline)

**Description:** Checked the index at documentation revision `d523a641af` and on a temporary export with the proposed updates. Checked the 63 revised pages for new broken internal links and removed headings.

**Result:** Added 23 guides and 35 links. Both indexes resolved 3,075 pages to 2,095 distinct paths. The proposed pages declared every link directly. All 1,788 primary examples matched their sources. No new unresolved internal references appeared. The full site build remains unverified.

---

### SDK, Knowledge, teams, workflows and search · 25 December 2026

**Status:** PASS (offline)

**Description:** Checked the index at documentation revision `d523a641af` and in a temporary export containing the proposed guide changes. Compared primary examples with their source scripts, then checked internal links and headings on the 70 updated pages.

**Result:** Added 22 guides and 33 links. Both indexes resolved 3,052 pages to 2,081 distinct paths. The guide pages supplied the links directly. All 1,788 primary examples matched their sources. No new unresolved internal references appeared. The full site build remains unverified.

---

### Agents, context, learning and vector stores · 25 December 2026

**Status:** PASS (offline)

**Description:** Compared the links at documentation revision `d523a641af` with a temporary export containing the proposed updates. Checked primary examples and internal references across the 71 changed pages, including search toolkit guides.

**Result:** Added 34 guides and 51 links. Both indexes mapped 3,030 pages to 2,061 distinct paths. The new guide pages linked directly to their examples. All 1,788 primary blocks matched the local scripts, and the comparison found no additional unresolved links to internal pages or headings. The full site build remains unverified.

---

### Observability, vector stores, tutorials and multimodal input · 25 December 2026

**Status:** PASS (offline)

**Description:** Checked the guide index against documentation revision `d523a641af` and a temporary export with the proposed updates. Compared page links, source paths, primary examples and internal references.

**Result:** Added 40 pages and 45 references. Both indexes resolved 2,996 pages to 2,047 distinct paths. The proposed guides supplied all 45 references directly. All 1,788 primary examples matched their sources. No new unresolved internal page or heading references appeared across the 47 changed pages. The full site build remains unverified.

---

### Toolkits, reasoning, AgentOS, tutorials and vector stores · 25 December 2026

**Status:** PASS (offline)

**Description:** Generated the index at documentation revision `d523a641af` and compared its links with a new index built in a temporary export containing the proposed guide updates.

**Result:** Added 47 pages and 52 references. Both versions mapped 2,956 pages to 2,027 paths. The proposed guides supplied all 52 references directly. All 1,788 primary blocks matched their cookbook sources. Across the 55 updated pages, the comparison found no additional unresolved links to internal pages or headings. The full site build remains unverified.

---

### History, sessions, remote execution, toolkits and vector stores · 25 December 2026

**Status:** PASS (offline)

**Description:** Generated and checked the index against documentation revision `d523a641af`. Rebuilt it after applying proposed guide changes in an isolated export.

**Result:** Added 43 pages and 62 script references, including three additions on previously indexed pages. Both indexes resolved 2,909 pages to 2,005 distinct paths. All 1,788 primary Python blocks matched their sources. The revised pages supplied all new references directly. No new unresolved internal links or headings were found across the 73 changed pages. The full site build remains unverified.

---

### Toolkits, workflows, tracing and vector stores · 24 December 2026

**Status:** PASS (offline)

**Description:** Checked the generated index at documentation revision `d523a641af`. Rebuilt it from a separate export with proposed guide changes applied.

**Result:** Added 53 guides and 70 script references. Both versions resolved 2,866 pages to 1,996 distinct paths. The updated guides supplied every new reference directly. All 1,788 primary Python blocks matched their source files. The 87 revised pages added no unresolved links to local pages or headings. The full site build remains unverified.

---

### MCP, memory, workflows and retrieval · 24 December 2026

**Status:** PASS (offline)

**Description:** Checked the index against documentation revision `d523a641af` and rebuilt it in a temporary export with the local proposals applied.

**Result:** Added 62 guides and 91 references. Both versions resolved 2,813 pages to 1,982 distinct paths. All 91 new references were discoverable directly from the revised pages. The proposals compiled and introduced no new unresolved local page links. This check did not build the full site.

---

### Database providers, reasoning, evaluation and vector stores · 24 December 2026

**Status:** PASS (offline)

**Description:** Generated the index from the pinned documentation. Compared it with the result from applying the local guide proposals to a temporary export and dropping the supplemental mappings for these pages.

**Result:** The index gained 109 guides and 125 references. Every new association was discoverable from the updated pages. The 2,751 pages point to 1,974 distinct cookbook paths. All 51 database usage pages have a matching adapter, component and sync or async example. The proposals introduced no new unresolved local page links.

---

### Client calls, evaluations and retrieval · 24 December 2026

**Status:** PASS (offline)

**Description:** Compared the pinned index with an export that included the updated guides. Called the release editor twice on loopback with simulated model responses and the same session ID.

**Result:** The second request reused the first response ID. Suite comparison showed a drop from one pass to zero when a candidate skipped the expected tool. The index gained 35 guides and 58 references. All new references remained discoverable on the temporary copy without the extra mappings. The 2,642 pages now point to 1,957 distinct cookbook paths.

---

### Background jobs, approvals, hooks, workflow stops and model settings · 24 December 2026

**Status:** PASS (offline)

**Description:** Regenerated the index from the pinned documentation and checked the same associations on a temporary copy with the companion changes applied.

**Result:** The 2,607 pages link to 1,949 distinct local files. The 28 new guides and three additional examples for the human review guide account for 42 new references. All 42 remained discoverable without the added mappings. In the workshop scripts, twelve paths needed no key and one used a simulated report. An isolated PostgreSQL job returned the same saved answer after starting a fresh AgentOS instance.

---

### Blocking and masking input · 24 December 2026

**Status:** PASS (offline)

**Description:** Checked the shared PII guide and the agent and team walkthroughs against the two receipt examples.

**Result:** All four references remained discoverable on the temporary docs copy with the new mappings disabled. The index now covers 2,579 pages. Both scripts stopped the synthetic address by default. The masked runs sent only asterisks in place of the address to the intercepted model.

---

### Skills, guardrails, MCP and provider guides · 24 December 2026

**Status:** PASS (offline)

**Description:** Added 42 guide routes and 53 references, including a second script for the existing MCP guide. Run `python cookbook/scripts/generate_docs_index.py --docs-repo ../agno-docs --check` with the pinned docs commit available locally.

**Result:** The index covers 2,576 pages. Applying the guide updates to a temporary copy preserved every association, including when the new guide mappings were disabled. The folder logs distinguish local execution from simulated model requests.

---

### Scheduler, workflows and provider guides · 24 December 2026

**Status:** PASS (offline)

**Description:** Added 76 references for 60 guides. Run `python cookbook/scripts/generate_docs_index.py --docs-repo ../agno-docs --check` with the pinned docs commit available locally.

**Result:** The index now covers 2,534 pages. A temporary copy with the corresponding guide updates kept every association when the new mappings were removed. One of the 60 guides already linked to a script. The 59 newly linked pages cover workflow reviews, AgentOS and model providers. See the individual logs for runtime checks.

---

### Provider, video and AgentOS guides · 24 December 2026

**Status:** PASS (offline)

**Description:** Added 95 guide routes and 103 links. Checked the Gemini guides that share a script but run different response modes, PostgreSQL guides with separate scripts, and AgentOS, Claude, Bedrock, OpenAI and video examples.

**Result:** All 61 generator tests passed. A disposable docs copy with the proposed edits resolved the same 2,294 routes after removing the new fallback mappings. The first comparison found 12 outdated Claude and Bedrock examples. After updating those proposals, all 1,788 pages with active source metadata matched their scripts. Keep the mappings until the docs pin includes the changes. This check covers code and links. See the individual examples for runtime results.

---

### Context, workflows, media, tracing and evaluation · 24 December 2026

**Status:** PASS (offline)

**Description:** Added 51 guide routes with 65 links. Checked that the Agent dependency guide points to a runnable Agent and the Team guide uses its own members. Reviewed both the basic and fallback OpenRouter examples and the audio and image lessons.

**Result:** All 61 index tests passed. The index matched all 2,199 linked routes in a disposable copy of the proposed documentation. Removing the fallback mappings for the 59 reviewed routes gave the same targets. All 1,754 pages with active source metadata matched their Python scripts. The pinned docs still need the mappings until the proposed edits land. No changes were published.

---

### Workflow, Team, model and tool guides · 24 December 2026

**Status:** PASS (offline)

**Description:** Regenerated the index after adding 79 guide routes and a second example for the Gemini Interactions guide. The [models](models/TEST_LOG.md) and [tools](tools/TEST_LOG.md) logs cover the six new guide scripts.

**Result:** All 61 index tests passed. The proposed docs matched all 2,148 route associations, including when the 80 reviewed routes used only their links in the updated pages. The Gemini test now checks both lessons and keeps an explicit source authoritative. These checks cover links and local files. Live providers and publication were outside the test.

---

### AgentOS and human review guides · 24 December 2026

**Status:** PASS (offline)

**Description:** Checked the index after linking 15 AgentOS guides and 24 human review pages, and moving six retired v0 entries to the historical section.

**Result:** The 59 index tests passed. All 2,069 route associations agreed with the combined local proposals. The six historical links matched the original scripts at their pinned commit. Service coverage is recorded in the [AgentOS](agent_os/TEST_LOG.md) and [human review](hitl/TEST_LOG.md) logs.

---

### 99_docs/related.json and INDEX.md

**Status:** PASS (offline, 24 December 2026)

**Description:** Moved the existing guide mappings into a data file and checked that the index was unchanged. Added 47 AgentOS routes, 11 state guides and one approvals overview. Regenerated the index from the pinned docs.

**Result:** All 53 generator tests passed, including validation of the checked-in links. All 2,030 route associations matched the local docs proposals. The new links also resolved without the 59 corresponding fallback entries. These checks cover script paths and example code. They do not exercise live services.

---

24 December 2026 · Agno 3.3.6 · Live OpenAI runs with temporary local storage.
The servers ran on separate loopback ports. Both returned a healthy status and
listed the expected agent in `/config`. Each received one non-streaming request
to `POST /agents/{agent_id}/runs` and shut down cleanly.

### sorting_hat.py

**Status:** PASS

**Description:** Ran `python cookbook/99_docs/sdk/setup/sorting_hat.py` with the three sample files.

**Result:** The response proposed a folder structure covering ideas.md, itinerary.md and receipts.csv.

---

### workbench.py

**Status:** PASS

**Description:** Ran `python cookbook/99_docs/sdk/setup/workbench.py` and asked when the return train leaves and how much lunch cost.

**Result:** The agent listed and read the sample files. It answered 17:10 and £12, citing itinerary.md and receipts.csv. This check covered file access and one response. It did not test memory across sessions.

---

### agno_assist.py

**Status:** PASS

**Description:** Ran the former Agno Assist example, now [in AgentOS](../05_agent_os/00_quickstart/agno_assist.py), and asked how to set up a basic agent with a link to the docs.

**Result:** The agent called `search_docs` via MCP and included an Agno documentation link. The generated code in its answer was not executed.

---

### 99_docs/INDEX.md

**Status:** PASS (offline, 24 December 2026)

**Description:** Checked 45 inline examples against their existing cookbook scripts at `30154b8393`. Compared Python syntax trees after removing module docstrings and lifting the main guard. Four blocks appeared inside other documentation components.

**Result:** All 45 guides resolved to one active script each. They are listed as related guides because they do not declare a source. The index check passed against the pinned docs revision and all 52 generator tests passed. This check verified the mapping only. Other code blocks on a guide page can cover separate tasks.

---

### 99_docs/INDEX.md · Tools, Teams, coding agents and model providers

**Status:** PASS (offline, 24 December 2026)

**Description:** Added 49 guides with 62 script associations. Checked the generated index against the pinned documentation at `d523a641af`. Rebuilt it again after applying the proposed page updates to a temporary copy.

**Result:** All 61 generator tests and the index check passed. The same 2,343 pages resolved to 1,889 distinct paths before and after the proposed documentation edits. All 1,788 primary Python blocks matched their active source files in the temporary copy. This checks source alignment and link targets. External services and the published site were not tested.

---

### 99_docs/INDEX.md · Coding agents, labeling, local models and hosted providers

**Status:** PASS (offline, 24 December 2026)

**Description:** Added 82 guides and 109 script associations. Checked the index against documentation revision `d523a641af` and rebuilt it in a temporary copy with the proposed edits.

**Result:** All 61 index tests and the index check passed. Both copies resolved the same 2,425 routes to 1,921 distinct paths. All 1,788 primary example blocks in the proposed pages matched the active scripts. The check covered source text and links. It did not run live services or build the full site.

---

### 99_docs/INDEX.md · AgentOS and provider walkthroughs

**Status:** PASS (offline, 24 December 2026)

**Description:** Added 61 script associations across 52 guides. Checked the index against documentation revision `d523a641af` and rebuilt it after applying the proposed edits in a temporary copy.

**Result:** All 61 generator tests and the index check passed. Both versions resolve 2,475 routes to 1,937 distinct files. The 50 additional routes include guides for scheduling, knowledge and learning. All 1,788 primary Python blocks matched their active scripts in the proposed documentation. No live providers or full site build.
