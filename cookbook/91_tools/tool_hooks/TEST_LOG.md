# Test log

## 2026-12-25 · Toolkit hook combinations

Checked in both development and demo Python. Each script imported in a fresh process without credentials. Runs used isolated temporary state and simulated model responses with outbound access blocked.

### tool_hook_in_toolkit.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/tool_hooks/tool_hook_in_toolkit.py` — Check a customer ID before a tool call.

**Result:** The fixture returned a profile for 456, blocked the simulated delete for 123 and exercised async lookup and deletion for 456.

---

### tool_hook_in_toolkit_with_state.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/tool_hooks/tool_hook_in_toolkit_with_state.py` — Look up a profile in session state.

**Result:** The hook replaced customer ID 456 with the matching JSON profile before calling the tool. The simulated model received that profile.

---

### tool_hook_in_toolkit_with_state_nested.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/tool_hooks/tool_hook_in_toolkit_with_state_nested.py` — Combine a state lookup and a logging hook.

**Result:** Both hooks passed the substituted profile through the nested call. The follow-up model request contained the profile for 456.

---

### tool_hooks_in_toolkit_nested.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/tool_hooks/tool_hooks_in_toolkit_nested.py` — Remove the customer name from profile results.

**Result:** Before the fix, the sync hook tried to parse a plain deletion message as JSON. Both sync and async hooks now remove the name from the lookup result, preserve the plain message for 456, and reject both operations for 123. All records and operations were fictional.

---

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
