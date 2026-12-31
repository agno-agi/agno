# Route a request to one member checks

## 27 December 2026 · Local checks

Replayed all 3 examples in this folder twice with temporary data and simulated responses. All passed offline. See individual results below.

## 2026-12-24

Each command shows the example entry point relative to the repository root. The offline replay ran each entry point twice in each of the development and demo environments with temporary state and simulated model responses. Network attempts were blocked. Tool inputs and service responses used local fixtures. Model choices, live services, output quality and latency remain unverified.

Imports, Ruff formatting, lint, import order, scoped mypy and the cookbook pattern check passed.

### language_router.py

**Status:** PASS (offline)

**Description:** Route a question by language and return the chosen member's reply directly.

`python cookbook/03_teams/01_modes/route/language_router.py`

**Result:** The three original requests reached their chosen members. The team returned each answer directly without a final synthesis call.

### specialist_router.py

**Status:** PASS (offline)

**Description:** Route a request to a single subject specialist.

`python cookbook/03_teams/01_modes/route/specialist_router.py`

**Result:** The original merge sort question reached the programmer, whose complexity explanation was returned directly.

### with_fallback.py

**Status:** PASS (offline)

**Description:** Give a generalist the requests that fall outside two specialties.

`python cookbook/03_teams/01_modes/route/with_fallback.py`

**Result:** The SQL member received the first query and the generalist received the code review question. The second answer appeared in the output.

## Earlier checks

An earlier style check required a docstring underline. The current cookbook format uses a short opening docstring.
