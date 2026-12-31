# Automatic feedback checks

## 28 December 2026 · Offline server checks

Used temporary SQLite, including a stand-in for PostgreSQL where needed. External requests were blocked and queue workers and scheduled runs were disabled.

| Example | Status | Result |
| --- | --- | --- |
| [automatic_feedback.py](automatic_feedback.py) | PASS | Checked the feedback Routine with and without --authorization. The signed server rejected anonymous discovery and accepted its temporary demo token. |

## 24 December 2026

### automatic_feedback.py

**Status:** PASS for offline startup and restart

**Description:** Ran the entry point in both modes with the listener intercepted, real AgentOS lifespans and isolated PostgreSQL 18. Blocked external connections and model calls. Reopened each application against its own schema.

**Result:** Each server registered one Goal, Source and on-demand Routine. IDs persisted across restarts. The signed mode returned HTTP 401 without a token and accepted its short-lived local token. Both modes stored a declared policy. Fifteen framework tests covered acceptance, attribution, permission checks and chat confirmation. Live review, Super Agent chat and UI interaction remain untested.
