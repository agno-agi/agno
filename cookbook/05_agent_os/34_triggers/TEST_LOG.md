# Test Log: 34_triggers

### github_issues.py --check (2026-12-14)

**Status:** PASS

**Description:** Sends five signed deliveries in process to an AgentOS with one trigger on `issues.opened` that continues on `issue_comment.created`: a new issue from a member, a redelivery of it, a member's comment on that issue, a comment on an issue the trigger never saw, and a new issue from someone outside the repository. The agent runs on `gpt-5.6-luna` with no tools.

**Result:** The new issue returned 202 with the trigger `started`, and the run wrote a triage that classed the issue as a bug and asked for the missing details. The redelivery returned the same run id with `"duplicate": true`. The comment returned `continued` with the same session id, and the second run answered using the first turn. The comment on the other issue and the outside sender returned `ignored` with their reasons. Two runs in total.

---

### schedule.py, loaded and started without serving (2026-12-14)

**Status:** PASS

**Description:** Imported the cookbook and ran the app's startup in process, then read the schedules table.

**Result:** The scheduler was on, and one schedule was stored: `daily-digest`, `0 9 * * 1-5`, `Europe/London`, endpoint `/agents/digest-writer/runs`, managed by `trigger:schedule-triggers`, enabled. Not waited on until a run fired.

---

### github_issues.py, served for a real repository webhook

**Status:** NOT RUN

**Description:** Serving for a real repository through ngrok, opening an issue and replying on it.

**Result:** Not run yet.

---
