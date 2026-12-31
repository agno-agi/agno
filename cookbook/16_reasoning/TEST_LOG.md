# Reasoning test log

## 28 December 2026 · Offline execution

**Status:** PASS (62 scripts)

**Description:** Imported each script in isolation and ran it against scripted model responses. The final run simulated provider capability checks after the first run blocked network lookups. The provider request tests also exercised 26 cases across 22 scripts in both development and demo environments.

**Result:** Verified model selection, tool calls, two-stage requests and local SQLite and Qdrant searches. Empty workshop indexes and incomplete event streams now stop with a clear error. No live models, market data, search or provider access were tested.

- [Quickstart](00_quickstart/TEST_LOG.md)
- [Tools](01_tools/TEST_LOG.md)
- [Models](02_models/TEST_LOG.md)
- [Agents](03_agents/TEST_LOG.md)
- [Teams](04_teams/TEST_LOG.md)

## 2026-12-24 · Offline checks

**PASS** Compiled and imported all 56 scripts without credentials, network access or working-directory writes. Ruff lint, import order, formatting and the recursive cookbook pattern check passed. Verified both historical OpenAI links and both historical Foundry links against their pinned sources.

Ran 50 entry points with simulated model responses, capability lookups and embeddings. Checked sync and async output and injected four failures. Exercised nine tool calls across six examples. Repeated the in-memory SQLite and Qdrant checks with fresh state. Six other entry points stopped at missing optional SDKs. Details are in the section logs.

No live models, local model downloads, web searches, finance requests or provider credentials were used. Offline results do not verify account access, model availability, pricing, real answers or model-driven tool selection.

- [agents](03_agents/TEST_LOG.md)
- [models](02_models/TEST_LOG.md)
- [teams](04_teams/TEST_LOG.md)
- [tools](01_tools/TEST_LOG.md)

## Earlier results

These results predate this update. Local paths reflect the current layout.

### cookbook/16_reasoning Structure Validation

**Status:** PASS

**Description:** Ran cookbook structure checker recursively and compiled all reasoning Python examples.

**Result:** `check_cookbook_pattern.py` reported zero violations and `python -m compileall` succeeded.

---
