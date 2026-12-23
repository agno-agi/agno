### diagnostic.py

**Status:** PASS

**Description:** Ran `python cookbook/09_evals/knowledge/diagnostic.py` offline.

**Result:** Both queries ran. HitRate was 0.5 against 0.9. The diagnostic returned 0 with would_pass false.

---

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

**Description:** Ran the full lookup and the lighting tag offline.

**Result:** The scalar and multiple identifiers matched. The tag run reported SAMPLE.

---

### grounded.py

**Status:** PASS

**Description:** Registered the suite with a shared agent on AgentOS and checked the example Markdown.

**Result:** The citation resolved to /returns and passed. No provider calls.

### optional_grounding.py

**Status:** PASS

**Description:** Ran `python cookbook/09_evals/knowledge/optional_grounding.py --list`.

**Result:** Listed all three cases with the suite agent and typed order lookup validation offline. Judge tests use deterministic responses.

---

### search_outage.py

**Status:** PASS

**Description:** Ran the offline listing for the shared guides suite.

**Result:** Listed search-down without calling a provider or reading an index.

---

### optional_grounding.py

**Status:** PASS

**Description:** Ran `python cookbook/09_evals/knowledge/optional_grounding.py --list` offline.

**Result:** The grouped CLI listed clarify, refuse and delivery on both runs, including the separately named order ID check. No hosted model was called.

---

### knowledge/history.py and _history_fixture.py

**Status:** PASS

**Description:** Ran offline discovery, projected search, a single case and the answer suite.

**Result:** The excerpt led to a tool read and two passing answers. The expanded page supplied the missing term directly.

---

### knowledge/search.py, diagnostic.py, evaluate.py and grounded.py

**Status:** PASS

**Description:** Ran the offline examples, including products discovery with the lighting tag and grounded registration without --run.

**Result:** Search and diagnostic reports serialized, the filtered listing succeeded and grounding registered without model calls.

---

### knowledge/history.py and evaluate.py discovery

**Status:** PASS

**Description:** Ran history.py --list, --suite history-answers --list and --name recent-turns. Ran evaluate.py --list and --suite products --tag lighting --list.

**Result:** The overview showed suite types, case counts and defaults. Selected suites showed questions, names and available tags. The history case passed offline.

---

### knowledge/search.py, diagnostic.py and grounded.py

**Status:** PASS

**Description:** Rechecked the offline search, diagnostic and grounding examples after the discovery changes.

**Result:** All three completed without live model calls.

---

### history.py, search.py, diagnostic.py, grounded.py, evaluate.py, search_outage.py and optional_grounding.py

**Status:** PASS

**Description:** Ran offline history discovery, including the memory tag, and checked the JSON reports for search, both answer modes and a single named case. Rechecked search, diagnostic and citation examples offline and listed the other three examples.

**Result:** Both full answer runs passed. Full-page context raised term coverage from 0.5 to 1.0. Both reports counted two cases, recorded first text before completion and reconciled the reader and judge costs. The single case reported SAMPLE.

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

### search.py and history.py after the retrieval merge

**Status:** PASS

**Description:** Ran both examples offline and checked the JSON reports for history search, answers and discovery filtered by the memory tag.

**Result:** Product ranks were 1 and 2. Filtering products returned SAMPLE. History search and answers passed, and both memory cases appeared in discovery.

---
