# Optimization checks

## 28 December 2026 · Offline execution

External services and model responses were simulated. The tokenizer cache was empty. After the download was blocked, both scripts ran with the built-in token estimate. Exact token counts remain unverified.

### recent_facts.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/04_optimization/recent_facts.py` in isolation.

**Result:** Sync and async returned the same two most recent facts. All three original records remained.

---

### summarize_preferences.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/04_optimization/summarize_preferences.py` in isolation.

**Result:** A simulated summary condensed four records to one in the preview. All four originals remained.

---

## 2026-12-24

Use `.venvs/demo/bin/python cookbook/14_memory/04_optimization/<file>`. The demo interpreter ran with local tokenizer data, temporary databases and blocked network connections.

| File | Offline status | Observed result |
| --- | --- | --- |
| `summarize_preferences.py` | PASS with fixture | The strategy read four facts, accepted a synthetic summary and printed both token counts. Summary quality remains unverified |
| `recent_facts.py` | PASS twice | Sync and async returned the same two recent facts. The preview used 11 tokens versus 15 and left three originals in the database |

No live model requests were made.
