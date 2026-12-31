# Parallel — Test Log

## 28 December 2026 · Nine Parallel examples

**PASS** Ran all nine scripts with external access blocked in development and demo Python. Intercepted Monitor API requests with parallel-web 1.10.0 and 1.3.2. The [monitor](competitive_intel_monitor.py) preview sent nothing. Listing and event lookups sent GET requests. Creation sent a single daily schedule and an error response stopped without a retry. No job was created.

Scripted model replies and provider fixtures exercised [search](quickstart.py), [extraction](extract_content.py), [report retrieval](deep_research.py), [team delegation](research_team.py) and [workflow handoff](research_workflow.py). The [assistant](research_assistant.py) retained its first reply in the second turn using temporary SQLite. [Knowledge and search](web_plus_knowledge.py) retrieved the sample policy from Chroma with local embedding fixtures. The [app](agent_os_app.py) exposed the research agent in an in-process GET to /config.

## 2026-12-24 provider configuration

**Status:** PASS for offline checks.

**Description:** Exercised local configuration with test values and network access blocked.

**Result:** Imported `agent_os_app.py` with placeholder keys and an isolated directory.
An in-process GET to `/config` returned HTTP 200 and listed the research
agent. No external API or browser session was used.

## 2026-12-24

**Status:** PASS for offline checks.

**Description:** Checked imports and entry points with networking disabled
in a temporary directory. The static check ran from the repository root.

```bash
.venv/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/92_integrations --recursive
```

**Result:** Imported all nine scripts. The eight CLIs had no filesystem or environment
effects. The server initialized an empty local `tmp/` directory. An in-process
GET to `/config` returned 200 and listed Parallel Research Agent. Ran the
entry points with model, ingestion and server startup calls replaced.
No actual search, document ingestion, task, monitor or listener ran.

## Earlier checks

Paths below reflect the new folder names.

## Static validation

### check_cookbook_pattern.py

**Status:** PASS

**Description:** Ran `.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/92_integrations/parallel --recursive`.

**Result:** Checked 9 files, 0 violations (docstrings, section banners, Create/Run order, main gates, emoji rules).

---

### ruff (format + check)

**Status:** PASS

**Description:** `ruff format` and `ruff check` over `cookbook/92_integrations/parallel`.

**Result:** 9 files left unchanged by format; ruff check clean.

---

## Runtime

**Status:** PENDING — requires `PARALLEL_API_KEY` (and `OPENAI_API_KEY` for the model/embeddings). Not run in this pass.

Notes for whoever runs these live:

| File | Status | Notes |
|------|--------|-------|
| `quickstart.py` | PENDING | Search; fastest smoke test |
| `extract_content.py` | PENDING | Extract from given URLs |
| `deep_research.py` | PENDING | Task API; base processor, can take minutes |
| `research_assistant.py` | PENDING | Writes `tmp/parallel_assistant.db` |
| `web_plus_knowledge.py` | PENDING | Needs `chromadb`; downloads a sample PDF; writes `tmp/chromadb` |
| `research_team.py` | PENDING | Team run; deep researcher uses Task API |
| `research_workflow.py` | PENDING | Writes `tmp/parallel_workflow.db` |
| `competitive_intel_monitor.py` | PENDING | Creates a server-side monitor; no events on first run |
| `agent_os_app.py` | PENDING | Starts AgentOS on http://localhost:7777 — boot then terminate |

---
