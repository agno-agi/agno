# Parallel tools test log

Both the development and demo environments ran the scripts with Parallel SDK 1.10.0 and simulated HTTP responses. The 32 checks in each environment covered previews, missing credentials, requests, results and errors. No live website, model or account was accessed. No paid task or recurring monitor was created.

### news_search.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/parallel/news_search.py`. Search the Python blog for recent releases.

**Result:** Only parallel_search was exposed. Verified the source domain, three-result default and failure response.

---

### parallel_tools.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/parallel/parallel_tools.py`. Read one page from the Python tutorial.

**Result:** Only parallel_extract was exposed. The requested page reached the extraction endpoint. An error was returned to the model on failure.

---

### company_enrichment.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/parallel/company_enrichment.py`. Collect a website and headquarters city as a JSON record.

**Result:** Checked the local preview, submitted schema, run ID, returned record and failed submission.

---

### market_research.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/parallel/market_research.py`. Compare public bike sharing prices in a research report.

**Result:** Submission and retrieval were separate. Retrying the result by ID made no additional submission.

---

### output_schemas.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/parallel/output_schemas.py`. Compare four ways to specify a task result.

**Result:** Verified all four schema requests, processor choices, preview and failure reporting.

---

### competitor_tracker.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/parallel/competitor_tracker.py`. Follow new product announcements from a company blog.

**Result:** The default sent no request. Explicit creation requested a daily schedule and showed the monitor ID. A rejected request exited with an error.

---

### investment_monitor.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/parallel/investment_monitor.py`. List existing monitors and read recent events from one of them.

**Result:** List and event requests were read-only. Verified the selected ID, limit of five, empty states and failed lookup.

---
