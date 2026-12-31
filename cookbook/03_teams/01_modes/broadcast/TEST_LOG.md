# Broadcast the same question checks

## 27 December 2026 · Local checks

Replayed all 6 examples in this folder twice with temporary data and simulated responses. All passed offline. See individual results below.

### review_undo_send.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/01_modes/broadcast/review_undo_send.py` from the repository root.

**Result:** All three reviewers received the original undo question.

---

### concurrent_member_agents.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/01_modes/broadcast/concurrent_member_agents.py` from the repository root.

**Result:** Both reviewers ran and the combined checklist reached the terminal.

---

## 2026-12-24

Each command shows the example entry point relative to the repository root. The offline replay ran each entry point twice in each of the development and demo environments with temporary state and simulated model responses. Network attempts were blocked. Tool inputs and service responses used local fixtures. Model choices, live services, output quality and latency remain unverified.

Imports, Ruff formatting, lint, import order, scoped mypy and the cookbook pattern check passed.

### customer_feedback.py

**Status:** PASS (offline)

**Description:** Compare three independent views of a change in customers.

`python cookbook/03_teams/01_modes/broadcast/customer_feedback.py`

**Result:** Each reviewer received the original note-taking question. The leader received the three reviews and printed the combined reply.

### debate.py

**Status:** PASS (offline)

**Description:** Moderate a debate on remote work.

`python cookbook/03_teams/01_modes/broadcast/debate.py`

**Result:** The two debaters received the same proposition. Both answers reached the moderator before the verdict.

### research_sweep.py

**Status:** PASS (offline)

**Description:** Check a technical topic against two sources and an independent critique.

`python cookbook/03_teams/01_modes/broadcast/research_sweep.py`

**Result:** All three async member requests reached a barrier before any was released. The two source tools received local fixtures. The leader received both findings and the critique.

### structured_debate.py

**Status:** PASS (offline)

**Description:** Ask Claude and OpenAI to debate one proposal and return a structured verdict.

`python cookbook/03_teams/01_modes/broadcast/structured_debate.py`

**Result:** Local Anthropic and OpenAI responses exercised both provider adapters. Claude received the two arguments and the script emitted the validated verdict as JSON.

## Earlier checks

An earlier style check required a docstring underline. The current cookbook format uses a short opening docstring.
