# Antigravity tool checks

## 2026-12-25 · Folder-defined agents

Checked in both development and demo Python. Each script imported in a fresh process without credentials. Runs used isolated temporary state and simulated model responses with outbound access blocked.

### antigravity_directory_tools.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/antigravity/antigravity_directory_tools.py` — Delegate a haiku request to a folder-defined agent.

**Result:** Simulated creation and a 409 response for an existing definition. Both routed the task through the configured agent ID with the folder’s sources. The fixture reply reached Gemini’s next intercepted request. Registration and execution were simulated throughout.

---

### cookbook/91_tools/antigravity/antigravity_agents_crud_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Checked one GET for names, pagination hints, an empty page and failed access with HTTP fixtures. No remote definition was created, changed, run or deleted.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

### cookbook/91_tools/antigravity/antigravity_tools.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Verified preview mode, missing credentials, the exact delegated task and returned environment ID using HTTP fixtures. An empty reply or failed request stopped the script. No hosted task ran.

**Result:** Passed in development and demo using temporary state with outgoing connections blocked.

---

### antigravity_snapshot_tools.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/antigravity/antigravity_snapshot_tools.py` twice in each environment with the real toolkit, local HTTP fixtures and a small tar archive.

**Result:** Imports required no credentials and created no files. The tool used the task's environment ID for the download. Reruns preserved both archives. Each preview stopped after ten entries without extraction. A missing key, failed task, failed download or malformed archive left no new output. The 31 toolkit tests also passed. No hosted task or live download ran.

---
