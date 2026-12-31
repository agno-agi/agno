# Sources checks

## 28 December 2026 · Offline server checks

Used temporary SQLite, including a stand-in for PostgreSQL where needed. External requests were blocked and queue workers and scheduled runs were disabled.

| Example | Status | Result |
| --- | --- | --- |
| [github_issues.py](github_issues.py) | PASS | Verified the SDK bugs Goal and its review Routine. The separate --chat database started without either record. No requests to GitHub. |
| [slack_threads.py](slack_threads.py) | PASS | Missing and blank channels were rejected before creating storage. A configured channel became the Slack Source. No Slack traffic. |

## 28 December 2026

Ran with temporary SQLite and outbound connections blocked.

| Example | Status | Result |
| --- | --- | --- |
| [heartbeat.py](heartbeat.py) | PASS | Two versions of the release notes produced a single backlog Task. |

## 24 December 2026

### heartbeat.py

**Status:** PASS

**Description:** Ran `python cookbook/08_company_os/04_sources/heartbeat.py` with and without `-O` using temporary SQLite and two local Markdown revisions. No model calls.

**Result:** Each scan printed the current text. Both retained the original run ID and one backlog task. Twelve related framework cases passed with sync and async SQLite, including repeat evidence, read tracking, stale hashes, completion and retention.

### github_issues.py

**Status** PASS offline on 24 December 2026

**Description** Used a temporary SQLite database, loopback HTTP, a scripted
model and a local GitHub response. Triggered the Routine twice and started
a separate server with `--chat`.

**Result** Both runs returned the same backlog task with the issue URL and
hash. A chat request created a Goal, a GitHub Source and a scheduled Routine.
No GitHub or model requests left the machine.

### slack_threads.py

**Status** PASS offline on 24 December 2026

**Description** Ran two on-demand reviews through the local HTTP server
with a simulated Slack thread, scripted Mini Agent and real intake tools.

**Result** The same backlog task retained the thread permalink and a hash.
The two Source suites passed 184 tests covering filtering, membership,
duplicates, delivery and policy checks. Live Slack and model calls were
not exercised.
