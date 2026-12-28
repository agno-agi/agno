# Shipping fixture verification

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### shipping.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/06_coding_agents/data/sample_project/shipping.py` from the repository root.

**Result:** Ran from a different working directory. The three fees were $8, $0 and $0. Checked 99, 100, 101 and rejection of negative subtotals.

---

### Read-only harness exercises — 2026-10-09

**Status:** PASS

**Description:** Claude and Codex read shipping.py and orders.json through their actual tools, both standalone and through AgentOS HTTP.

**Result:** Both explained small=8, boundary=0 and large=0. The integration suite compared all fixture-file hashes before and after every case; they remained unchanged. This fixture is input data, not a runnable agent cookbook.


### Framework path consolidation — 2026-10-09

**Status:** PASS

**Description:** Both providers read this fixture from its new location under
`cookbook/06_coding_agents/data/sample_project`, through standalone and HTTP/SSE runs.

**Result:** All nine acceptance cases passed in 60.23s; file hashes remained
unchanged and the shipping answers were correct. See the parent TEST_LOG.

## Offline verification, 2026-12-24

No changes were made to the input project.

### shipping.py

**Status:** PASS (offline)

**Description:** Applied the fee function to orders.json and to a negative subtotal.

**Result:** The three fees were 8, 0 and 0. A negative subtotal raised ValueError.

---
