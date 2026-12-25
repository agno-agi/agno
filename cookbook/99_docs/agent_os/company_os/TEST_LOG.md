# Offline checks, 2026-12-25

Both development and demo Python ran against the local framework. Temporary
working directories, blocked networking and intercepted Uvicorn launches kept
the exercises local. All four imports were silent with provider SDKs hidden.
No real GitHub, Slack, model or PostgreSQL calls. The scheduler executor was
driven through in-process HTTP with periodic polling disabled.

### company_app.py

**Status:** PASS

**Description:** Ran the app factory twice against one SQLite file. Triggered
the real Routine twice with synthetic GitHub responses and a scripted model.

**Result:** One saved Goal and on-demand Routine survived restart. The reader
returned both an issue and a PR. Two runs produced one backlog Task with
matching evidence. Rate limiting surfaced as an error. Scheduling, pausing,
resuming and clearing the schedule worked. An unapproved Project blocked
acceptance, and an open Task blocked Project completion. The queue option
rejected missing or invalid URLs and configured a separate PostgreSQL adapter.
No live worker was started.

### manager_app.py

**Status:** PASS

**Description:** Sent an in-process team request with scripted responses.
Tested the separate Slack configuration with fake channel discovery.

**Result:** Super Agent ran the Editor and returned the edited text. A trace
was stored. Slack mode refused missing settings and registered a 15-minute
UTC schedule with synthetic settings. Anonymous Goal access returned 401,
a scoped token succeeded and an unassigned sender failed the team permission
check. Demo Python used a cached Slack Bolt dependency. No message was sent.

### preview_sources.py

**Status:** PASS

**Description:** Ran twice with temporary Markdown files.

**Result:** Only the two selected Markdown files appeared, and the local Git
reader returned the single migration file. Both excluded the draft. The
temporary directories were removed after each run.

### preview_policies.py

**Status:** PASS

**Description:** Ran twice and inspected both validated policies.

**Result:** Both limited the executor selection. The ongoing policy set a
two-Task limit. The trial expired in seven days with three acceptances.
No policy was saved or activated.

## Regression coverage

Both interpreters passed 328 tests for Goals, GitHub Sources, Findings and
Super Agent proactive checks. Ruff, import sorting, formatting, cookbook
pattern checks, Python 3.10 grammar and focused mypy passed on the four files.
