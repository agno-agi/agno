# Deep research checks

## 28 December 2026 · Local supplier review

**PASS** [review.py](review.py) ran in both Python environments without credentials for external services. The regression test checks the supplier, margin, delivery ratio and recommendation to inspect monthly data.

25 December 2026. PASS in the development and demo environments. All imports ran without credentials. Model and embedding responses were scripted. HTTP checks used in-process requests. No live services or listeners were used. These checks cover control flow and data handling. They do not establish model quality or provider availability.

### [review.py](review.py)

**Status:** PASS

**Description:** Run the fictional Alder supplier review locally. Two independent checks calculate gross margin and on-time delivery. The risk step combines both results with the market context.

**Result:** Two runs produced 30% and 84%, with both children nested under Investigation. The risk step rejected missing evidence.

---

### [decision.py](decision.py)

**Status:** PASS

**Description:** Turn the review into a typed proposal. A pilot extension needs a positive budget up to $5,000. The other recommendations require zero. No money is committed.

**Result:** A schema response reached human review. The script rejected a budget for a non-extension and surfaced a provider rejection.

---

### [orchestration.py](orchestration.py)

**Status:** PASS

**Description:** Let a Gemini lead select reviewers or use `--broadcast` to request both perspectives. Compare the member responses with the synthesis.

**Result:** A scripted Gemini response delegated to Operations. Broadcast consulted both specialists and failed on an incomplete review.

---

### [grounding.py](grounding.py)

**Status:** PASS

**Description:** Combine a standing 90% threshold, a searchable delivery report and one read-only tool for the previous quarter’s memo.

**Result:** A real in-memory Chroma search and a local file read returned both quarters. Missing tools and a rejected request surfaced errors.

---

### [learning.py](learning.py)

**Status:** PASS

**Description:** Pass a reusable comparison method between two agents with separate histories and one shared learning store.

**Result:** The second reviewer retrieved the first reviewer’s saved method from in-memory Chroma. A skipped save and provider rejection surfaced errors.

---

### [serve_review.py](serve_review.py)

**Status:** PASS

**Description:** Expose the local review over HTTP. Each request supplies a question about the same fixed evidence.

**Result:** The service refused a missing key. Missing and invalid bearer tokens returned 401. Authenticated requests returned the memo and a completion event in streaming mode.
