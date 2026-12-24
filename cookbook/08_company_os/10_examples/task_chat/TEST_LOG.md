# Task chat checks

## 24 December 2026

### release_notes.py

**Status** PASS offline

**Description** Used temporary PostgreSQL 18 and scripted models with
the real chat endpoint, worker and component registry.

**Result** An immediate request queued work as Sam. Mini Agent delegated
to Release Writer and the task reached review with a completed invocation.
A second request stayed ready with no job. All 112 focused Mini Agent
tests passed. Live model decisions and UI confirmations remain unverified.

### investigate_export.py

**Status** PASS offline

**Description** Started both tasks through the chat endpoint with a
scripted model. Used the real queue and a three-second log check.

**Result** A second chat request completed while the workflow was still
running. The investigator's first run recorded both read tools. A reviewer
returned it through the transition endpoint and started it from chat.
The second attempt recorded a dry run in the same worker session. No AWS
or live model calls were made.

### Chat decisions and linked work

**Status** PASS for all 465 cases across three environments

**Description** Ran six focused suites covering decisions, acceptance,
approvals, continuation, linked work and task tools.

**Result** 461 passed in the development environment. Three AWS provider
cases passed on a second run in the demo environment. The Mistral adapter case
passed with the locally cached Mistral SDK 3.14.0 in an isolated folder.
