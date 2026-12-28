# Stream a team response checks

## 28 December 2026 · Read the leader stream

**PASS** Replayed team_events.py and the three team_streaming.py modes in both interpreters. Verified member and leader events and simulated request failures with scripted model replies and tool data. No live finance, search or model calls.

## 27 December 2026 · Offline replay

**PASS** · All 2 scripts in this section passed offline checks.

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 2026-12-24

Each command shows the example entry point relative to the repository root. The offline replay ran each entry point twice in each of the development and demo environments with temporary state and simulated model responses. Network attempts were blocked. Tool inputs and service responses used local fixtures. Model choices, live services, output quality and latency remain unverified.

Imports, Ruff formatting, lint, import order, scoped mypy and the cookbook pattern check passed.

### team_events.py

**Status:** PASS (offline)

**Description:** Distinguish team delegation from member tool events in an async stream.

`python cookbook/03_teams/07_streaming/team_events.py`

**Result:** The stream included lifecycle events, two delegations, both member tools and the two chunks of team text in order. A simulated provider failure raised a runtime error.

### team_streaming.py

**Status:** PASS (offline)

**Description:** Compare the same market data request across three streaming APIs.

`python cookbook/03_teams/07_streaming/team_streaming.py sync`

`python cookbook/03_teams/07_streaming/team_streaming.py async`

`python cookbook/03_teams/07_streaming/team_streaming.py events`

**Result:** After correcting the split question, all three modes sent the full request for the NVDA price and a headline about NVIDIA. Sync, async and event modes each invoked the two fixture tools and displayed both chunks. A simulated provider failure in event mode raised a runtime error.

## Earlier checks

Both scripts in the 2026-02-15 test timed out after 30 seconds. Live latency for these revised versions remains unverified.
