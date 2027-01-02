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

### knowledge/search.py, evaluate.py and grounded.py

**Status:** PASS

**Description:** Ran the offline examples, including products discovery with the lighting tag and grounded registration without --run.

**Result:** Search reports serialized, the filtered listing succeeded and grounding registered without model calls.

---

### knowledge/history.py and evaluate.py discovery

**Status:** PASS

**Description:** Ran history.py --list, --suite history-answers --list and --name recent-turns. Ran evaluate.py --list and --suite products --tag lighting --list.

**Result:** The overview showed suite types, case counts and defaults. Selected suites showed questions, names and available tags. The history case passed offline.

---

### knowledge/search.py and grounded.py

**Status:** PASS

**Description:** Rechecked the offline search and grounding examples after the discovery changes.

**Result:** Both completed without live model calls.

---

### search.py

**Status:** PASS

**Description:** Ran the full lookup and the lighting tag offline.

**Result:** The scalar and multiple identifiers matched. The tag run reported PASS for the selected cases.

---

### search.py (PR #12608)

**Status:** PASS

**Description:** Ran `cookbook/09_evals/knowledge/search.py` on the original PR and the local changes.

**Result:** The full product run passed with first ranks 1 and 2. The lighting sample reported PASS with sampled=True and rank 2.

---

### indexes.py (PR #12608)

**Status:** PASS

**Description:** Ran `cookbook/09_evals/knowledge/indexes.py` against disposable PostgreSQL with pgvector, three product chunks, two published local pages and deterministic embeddings on the original PR and the local changes.

**Result:** Both reports ranked the returns content first with zero errors. The page report recorded a corpus revision.

---

### repeated_runs.py

**Status:** PASS

**Description:** Ran the offline answer and retrieval suites with `--repeat 3 --json-output` before and after setting `STABLE=1`. Compared the saved reports offline with `--compare` for both `history-search` and `history-answers`.

**Result:** The first run exited 1 as intended. The answer passed twice. The guide ranked second once, so the second round failed its HitRate@1 limit despite a pooled value of 2/3. The report counted 126 tokens across three answers and showed full cost coverage. The stable version exited 0, and the comparisons showed the pass rate increasing from 2/3 to 3/3 and reciprocal rank increasing from 0.833 to 1.

---
