# Give members different tasks checks

## 2026-12-24

Each command shows the example entry point relative to the repository root. The offline replay ran each entry point twice in each of the development and demo environments with temporary state and simulated model responses. Network attempts were blocked. Tool inputs and service responses used local fixtures. Model choices, live services, output quality and latency remain unverified.

Imports, Ruff formatting, lint, import order, scoped mypy and the cookbook pattern check passed.

### 01_basic.py

**Status:** PASS (offline)

**Description:** Pass a researcher's notes to a writer for a short explanation.

`python cookbook/03_teams/02_modes/coordinate/01_basic.py`

**Result:** The researcher returned notes. The writing task included them and the draft reached the leader.

### 02_with_tools.py

**Status:** PASS (offline)

**Description:** Delegate news and stock lookup to members with different tools.

`python cookbook/03_teams/02_modes/coordinate/02_with_tools.py`

**Result:** The Hacker News reader received two fixture titles. The other member received a price of 15.6250 from the quote tool. A separate missing-price case returned an unavailable result.

### 03_structured_output.py

**Status:** PASS (offline)

**Description:** Combine two analysts’ findings in a typed company brief.

`python cookbook/03_teams/02_modes/coordinate/03_structured_output.py`

**Result:** Both analyst responses reached the leader. The script printed validated company, strength and risk fields.

## Earlier checks

An earlier style check required a docstring underline. The current cookbook format uses a short opening docstring.
