# Test log

## 28 December 2026 · Toolkit hooks

### [tool_hook_in_toolkit.py](tool_hook_in_toolkit.py)

**Status:** PASS (offline)

**Description:** Ran both operations for customers 456 and 123 with the sync and async hooks. Used scripted OpenAI responses in development and demo Python with network access blocked.

**Result:** The follow-up requests contained the Basic plan without a name or the unchanged deletion preview. Both operations stopped for the protected ID. No records were changed.

### [tool_hook_in_toolkit_with_state.py](tool_hook_in_toolkit_with_state.py)

**Status:** PASS (offline)

**Description:** Used scripted responses for three IDs and inspected the trace and tool output in both environments.

**Result:** The tool returned eight Team seats and two Basic seats for the two known customers. Customer 789 produced an error before the tracing hook ran.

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
