# Test Log -- 09_hooks

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### post_hook_output.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates post hook output. Ran successfully and produced expected output.
**Result:** Completed successfully in 22s.

---

### pre_hook_input.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates pre hook input. Ran successfully and produced expected output.
**Result:** Completed successfully in 65s.

---

### session_state_hooks.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates session state hooks. Ran successfully and produced expected output.
**Result:** Completed successfully in 43s.

---

### stream_hook.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates stream hook. Ran successfully and produced expected output.
**Result:** Completed successfully in 19s.

---

### tool_hooks.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates tool hooks. Ran successfully and produced expected output.
**Result:** Completed successfully in 6s.

---

---

### notify_when_done.py

**Status:** NOT RUN LIVE
**Description:** Posts to Slack and calls a function when a run ends. No OpenAI or Slack credentials were available, so the file was loaded with a scripted model and the Slack client pointed at a local stub server.
**Result:** One message was posted for a completed run and one for a failed run. Needs a run with real credentials.

---
