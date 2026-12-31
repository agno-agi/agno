# Scenario testing log

## 28 December 2026 · Vegetarian dinner

**PASS** Both interpreters ran vegetarian_recipe.py with a simulated Scenario adapter and scripted model replies. Verified passing and failing verdicts, history within a thread, isolation across threads, provider errors and empty replies. The Scenario package and live judge were not exercised.

## 2026-12-25 · [vegetarian_recipe.py](vegetarian_recipe.py)

**Status:** PASS with offline fixtures in both development and demo environments.

**Description:** Simulated the Scenario interface and OpenAI responses. Ran
real Agno turns in two in-memory threads and exercised the guide's pytest
wrapper with positive and negative outcomes.

**Result:** The second turn included the first exchange once. A different
thread started empty. The chef sent no previous response ID and requested
`store=False`. Rejected and empty replies stopped the run. The default
installation lacked `langwatch-scenario`, so the real Scenario SDK, simulator
and judge behavior remain unverified. No network requests were made.
