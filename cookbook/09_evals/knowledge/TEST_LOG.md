### search.py

**Status:** PASS

**Description:** Ran the offline product lookup.

**Result:** Duplicate SKUs collapsed and the second distinct product matched.

---

### indexes.py

The import requires pgvector. Database and embedding execution requires prepared indexes and credentials and was left untested.

### search.py

**Status:** PASS

**Description:** Ran the full lookup and the lighting tag offline.

**Result:** The scalar and multiple identifiers matched. The tag run reported SAMPLE.

---

### search.py (PR #12608)

**Status:** PASS

**Description:** Ran `cookbook/09_evals/knowledge/search.py` on the original PR and the local changes.

**Result:** The full product run passed with first ranks 1 and 2. The lighting sample reported SAMPLE with rank 2.

---

### indexes.py (PR #12608)

**Status:** PASS

**Description:** Ran `cookbook/09_evals/knowledge/indexes.py` against disposable PostgreSQL with pgvector, three product chunks, two published local pages and deterministic embeddings on the original PR and the local changes.

**Result:** Both reports ranked the returns content first with zero errors. The page report recorded a corpus revision.

---
