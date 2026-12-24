# Broadcast the same question checks

## 2026-12-24

Each command shows the example entry point relative to the repository root. The offline replay ran each entry point twice in each of the development and demo environments with temporary state and simulated model responses. Network attempts were blocked. Tool inputs and service responses used local fixtures. Model choices, live services, output quality and latency remain unverified.

Imports, Ruff formatting, lint, import order, scoped mypy and the cookbook pattern check passed.

### 01_basic.py

**Status:** PASS (offline)

**Description:** Compare three independent views of a change in customers.

`python cookbook/03_teams/02_modes/broadcast/01_basic.py`

**Result:** Each reviewer received the original note-taking question. The leader received the three reviews and printed the combined reply.

### 02_debate.py

**Status:** PASS (offline)

**Description:** Moderate a debate on remote work.

`python cookbook/03_teams/02_modes/broadcast/02_debate.py`

**Result:** The two debaters received the same proposition. Both answers reached the moderator before the verdict.

### 03_research_sweep.py

**Status:** PASS (offline)

**Description:** Check a technical topic against two sources and an independent critique.

`python cookbook/03_teams/02_modes/broadcast/03_research_sweep.py`

**Result:** All three async member requests reached a barrier before any was released. The two source tools received local fixtures. The leader received both findings and the critique.

### 04_structured_debate.py

**Status:** PASS (offline)

**Description:** Ask Claude and OpenAI to debate one proposal and return a structured verdict.

`python cookbook/03_teams/02_modes/broadcast/04_structured_debate.py`

**Result:** Local Anthropic and OpenAI responses exercised both provider adapters. Claude received the two arguments and the script emitted the validated verdict as JSON.

## Earlier checks

An earlier style check required a docstring underline. The current cookbook format uses a short opening docstring.
