# Test log

## 24 December 2026

Imported without API keys and ran the following examples twice in both environments with scripted model replies. Public story lookups used HTTP fixtures. Provider behavior and live data remain unverified.

### pre_and_post_hooks.py

**Status:** PASS (offline)

**Description:** Observe a streaming tool. Run `.venvs/demo/bin/python cookbook/91_tools/tool_hooks/pre_and_post_hooks.py`.

**Result:** Both pre-hooks ran before their post-hooks. The post-hooks saw a generator and an async generator before either yielded. Both sets of titles reached the model.

---
