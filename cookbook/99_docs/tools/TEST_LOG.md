# Test log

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
