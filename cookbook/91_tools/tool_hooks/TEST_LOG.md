# Test log

## 25 December 2026 · Offline tool hooks

Run from the repository root with `python cookbook/91_tools/tool_hooks/<filename>`. Both development and demo imported each file in a fresh process without credentials or local files. The runs used isolated temporary state, synthetic credentials and intercepted SDK requests. All scripts surfaced a simulated model error and a skipped tool. Web search returned fixture results. Live provider access, charges and answer quality remain unverified.

| Example | Status | Observed result |
| --- | --- | --- |
| [message_history_in_hooks.py](message_history_in_hooks.py) | PASS | Both hooks saw two messages and the post-hook received the sample forecast before the final response. |
| [tool_hook.py](tool_hook.py) | PASS | Sync and async hooks printed start and finish around the tool. The synthetic search result reached the following model request in each mode. |

---

## 24 December 2026

Imported without API keys and ran the following examples twice in both environments with scripted model replies. Public story lookups used HTTP fixtures. Provider behavior and live data remain unverified.

### pre_and_post_hooks.py

**Status:** PASS (offline)

**Description:** Observe a streaming tool. Run `.venvs/demo/bin/python cookbook/91_tools/tool_hooks/pre_and_post_hooks.py`.

**Result:** Both pre-hooks ran before their post-hooks. The post-hooks saw a generator and an async generator before either yielded. Both sets of titles reached the model.

---
