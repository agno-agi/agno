# Reasoning test log

## 2026-12-24 · Offline checks

**PASS** Compiled and imported all 56 scripts without credentials, network access or working-directory writes. Ruff lint, import order, formatting and the recursive cookbook pattern check passed. Verified both historical OpenAI links and both historical Foundry links against their pinned sources.

Ran 50 entry points with simulated model responses, capability lookups and embeddings. Checked sync and async output and injected four failures. Exercised nine tool calls across six examples. Repeated the in-memory SQLite and Qdrant checks with fresh state. Six other entry points stopped at missing optional SDKs. Details are in the section logs.

No live models, local model downloads, web searches, finance requests or provider credentials were used. Offline results do not verify account access, model availability, pricing, real answers or model-driven tool selection.

- [agents](agents/TEST_LOG.md)
- [models](models/TEST_LOG.md)
- [teams](teams/TEST_LOG.md)
- [tools](tools/TEST_LOG.md)

## Earlier results

These results predate this update. Local paths reflect the current layout.

### cookbook/16_reasoning Structure Validation

**Status:** PASS

**Description:** Ran cookbook structure checker recursively and compiled all reasoning Python examples.

**Result:** `check_cookbook_pattern.py` reported zero violations and `python -m compileall` succeeded.

---
