# Antigravity tool checks

### antigravity_snapshot_tools.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/antigravity/antigravity_snapshot_tools.py` twice in each environment with the real toolkit, local HTTP fixtures and a small tar archive.

**Result:** Imports required no credentials and created no files. The tool used the task's environment ID for the download. Reruns preserved both archives. Each preview stopped after ten entries without extraction. A missing key, failed task, failed download or malformed archive left no new output. The 31 toolkit tests also passed. No hosted task or live download ran.

---
