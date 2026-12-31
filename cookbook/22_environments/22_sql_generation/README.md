# SQL Generation

Generate a typed SQL string, execute it against an in-memory fixture, and score the
result rows rather than the query's wording. The tasks combine temporal rules, joins,
and window functions so a strong model does not saturate on `SELECT ... WHERE`.

## Files

- `reserve_inventory.py` — replay inventory events whose reserve and release validity depends on
  prior accepted state.
- `joins.py` — join organizations, tickets, response history, SLA policy, and holidays
  to count business-minute response time.
- `window_functions.py` — retain a recursively derived stock trajectory and find every
  upward threshold crossing with a window comparison.

## When to use

Use executable scoring when many SQL strings can be correct and exact text comparison
would reject valid alternatives. These examples use read-only in-memory SQLite; for
constrained code outputs, continue to [`23_code_fixes/`](../23_code_fixes/).

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.

These scripts execute model-generated SQL in a fresh, in-memory SQLite
database with sample data. They enable query-only mode and limit SQLite
steps and result rows. Run them in an isolated process. These limits do
not make arbitrary SQL safe to run against a real database.

```bash
.venvs/demo/bin/python cookbook/22_environments/22_sql_generation/reserve_inventory.py
.venvs/demo/bin/python cookbook/22_environments/22_sql_generation/joins.py
.venvs/demo/bin/python cookbook/22_environments/22_sql_generation/window_functions.py
```

Requires `OPENAI_API_KEY`; no database service is needed.
