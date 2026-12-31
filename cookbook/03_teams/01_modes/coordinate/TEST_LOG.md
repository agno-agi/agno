# Give members different tasks checks

## 27 December 2026 · Local checks

Replayed all 4 examples in this folder twice with temporary data and simulated responses. All passed offline. See individual results below.

### nested_teams.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/01_modes/coordinate/nested_teams.py` from the repository root.

**Result:** The writing team received the research summary before producing the brief.

---

## 2026-12-24

Each command shows the example entry point relative to the repository root. The offline replay ran each entry point twice in each of the development and demo environments with temporary state and simulated model responses. Network attempts were blocked. Tool inputs and service responses used local fixtures. Model choices, live services, output quality and latency remain unverified.

Imports, Ruff formatting, lint, import order, scoped mypy and the cookbook pattern check passed.

### research_and_write.py

**Status:** PASS (offline)

**Description:** Pass a researcher's notes to a writer for a short explanation.

`python cookbook/03_teams/01_modes/coordinate/research_and_write.py`

**Result:** The researcher returned notes. The writing task included them and the draft reached the leader.

### with_tools.py

**Status:** PASS (offline)

**Description:** Delegate news and stock lookup to members with different tools.

`python cookbook/03_teams/01_modes/coordinate/with_tools.py`

**Result:** The Hacker News reader received two fixture titles. The other member received a price of 15.6250 from the quote tool. A separate missing-price case returned an unavailable result.

### structured_output.py

**Status:** PASS (offline)

**Description:** Combine two analysts’ findings in a typed company brief.

`python cookbook/03_teams/01_modes/coordinate/structured_output.py`

**Result:** Both analyst responses reached the leader. The script printed validated company, strength and risk fields.

## Earlier checks

An earlier style check required a docstring underline. The current cookbook format uses a short opening docstring.
