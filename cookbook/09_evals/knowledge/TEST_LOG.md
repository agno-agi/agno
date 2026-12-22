### search.py

**Status:** PASS

**Description:** Ran the offline product lookup.

**Result:** Duplicate SKUs collapsed and the second distinct product matched.

---

### indexes.py

The import requires pgvector. Database and embedding execution requires prepared indexes and credentials and was left untested.

---

### evaluate.py

**Status:** PASS

**Description:** Listed the answer case with its shared suite agent using `--list` and ran `--suite products --workers 2`.

**Result:** Both evaluations listed offline. Only the product search ran. The model-backed answer was not executed.

---

### search.py

**Status:** PASS

**Description:** Ran the full lookup and the lighting category offline.

**Result:** The scalar and multiple identifiers matched. The category run reported SAMPLE.

---

### grounded.py

**Status:** PASS

**Description:** Registered the suite with a shared agent on AgentOS and checked the example Markdown.

**Result:** The citation resolved to /returns and passed. No provider calls.

### optional_grounding.py

**Status:** PASS

**Description:** Ran `python cookbook/09_evals/knowledge/optional_grounding.py --list`.

**Result:** Listed all three cases with the suite agent and shared checks offline. Judge tests use deterministic responses.

---

### optional_grounding.py

**Status:** PASS

**Description:** Listed the delivery suite with a typed order lookup and shared result validation.

**Result:** All three cases constructed offline. The model-backed suite was not run.

---
