# Workflow checks

## 28 December 2026

**Status:** PASS (offline)

**Description:** Imported 149 runnable scripts and one shared WebSocket helper in separate processes with credentials removed and external requests blocked. Three package markers were excluded. Each example also had a focused behavior check through its entry point, workflow object or application.

**Result:** Verified the three [starter workflows](00_quickstart/TEST_LOG.md), all 14 [CEL examples](07_cel_expressions/TEST_LOG.md) and 47 [human review examples](08_human_in_the_loop/TEST_LOG.md). Covered local branches, nested workflows, cancellation, state, file handoff and event replay. The checks included temporary SQLite storage, scripted terminal decisions, in-process AgentOS requests and disposable loopback servers. Longer-running clients reconnected to the same run. The book club client completed two runs and the server rejected an incorrect key.

The local checks used scripted provider replies and search data. They do not establish live service behavior, model quality or latency. The media router used the storyboard path. No image was generated. ReportLab was supplied from an existing local package cache for the PDF example.

Formatting, lint, cookbook patterns, guide links, run commands and the pinned documentation index passed. The focused cookbook and workflow suites passed 547 tests. See [the chapter guide](README.md) to choose an example.
