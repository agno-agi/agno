# Test log

## 24 December 2026

Imported without API keys and ran the following examples twice in both environments with scripted model replies. Provider behavior and live data remain unverified.

### retry_tool_call.py

**Status:** PASS (offline)

**Description:** Request one more ingredient. Run `.venvs/demo/bin/python cookbook/91_tools/exceptions/retry_tool_call.py`.

**Result:** The next model input contained the tool feedback after milk and oats. The saved list ended with milk, oats and bananas.

---

### retry_tool_call_from_post_hook.py

**Status:** PASS (offline)

**Description:** Retry from a post-hook. Run `.venvs/demo/bin/python cookbook/91_tools/exceptions/retry_tool_call_from_post_hook.py`.

**Result:** The post-hook requested two more items, then one. The next inputs included the feedback and SQLite retained all three items.

---

### stop_agent_exception.py

**Status:** PASS (offline)

**Description:** Stop with a partial list. Run `.venvs/demo/bin/python cookbook/91_tools/exceptions/stop_agent_exception.py`.

**Result:** One model request and one tool call completed the run. The reason was in the tool result. SQLite retained only milk.

---
