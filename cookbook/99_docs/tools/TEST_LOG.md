# Test log

## 25 December 2026 · Review a Supabase migration plan

### supabase_schema.py

**Status:** PASS (offline)

**Description:** `python cookbook/99_docs/tools/supabase_schema.py` — Ask for confirmation before listing tables and drafting a schema migration.

**Result:** Both interpreters connected to a local in-memory MCP server with a simulated model. Blank and negative replies prevented the lookup. Both forms of yes retrieved the public schema once. The model saw only list_tables. Missing settings, no tool request and a failed lookup produced no plan. No hosted project, external writes or real credentials were used.

---

## 25 December 2026 · Guide checks

Both development and demo ran in isolated directories. External requests were blocked and model responses were simulated where needed. Live services remain unverified.

### order_status.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/tools/order_status.py`. Look up a delivery date with one Python function.

**Result:** Returned the Friday delivery for ORD-123 and an unknown order response for ORD-000.

---

### library_toolkit.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/tools/library_toolkit.py`. Share one catalog across two methods and register a synchronous and an asynchronous lookup under one name.

**Result:** Verified the same two registered names in both modes. The sync lookup returned two and the async lookup returned zero. Both returned zero for an unknown title.

---

## 24 December 2026

Imported without API keys and ran the following examples twice in both environments with scripted model replies. Public story lookups used HTTP fixtures. Provider behavior and live data remain unverified.

### agent_parameter.py

**Status:** PASS (offline)

**Description:** Read the calling agent's model. Run `.venvs/demo/bin/python cookbook/99_docs/tools/agent_parameter.py`.

**Result:** The injected Agent was absent from the model-facing arguments. The tool returned gpt-6.1-terra to the model.

---

### stop_at_limit.py

**Status:** PASS (offline)

**Description:** Stop at a threshold. Run `.venvs/demo/bin/python cookbook/99_docs/tools/stop_at_limit.py`.

**Result:** 150 completed after one request. At 100 the tool result went back to the model for a second request.

---

### replace_team_tools.py

**Status:** PASS (offline)

**Description:** Replace a team's tools. Run `.venvs/demo/bin/python cookbook/99_docs/tools/replace_team_tools.py`.

**Result:** The leader had only the two new lookups and delegation. Both sample values reached the leader, and the reporter's sentence came back.

---

### confirm_headlines.py

**Status:** PASS (offline)

**Description:** Approve a cached lookup. Run `.venvs/demo/bin/python cookbook/99_docs/tools/confirm_headlines.py`.

**Result:** Two approvals produced one lookup. Declining immediately made no lookup. After an approved call the next rejection withheld the cached result from the second response.

---

### library_toolkit.py

**Status:** PASS (local, 2026-12-25)

**Description:** Request counts for two titles with the same toolkit.

**Result:** The simulated tool requests used the synchronous lookup first and the asynchronous lookup second. Verified with the development and demo interpreters with external connections blocked.

---
