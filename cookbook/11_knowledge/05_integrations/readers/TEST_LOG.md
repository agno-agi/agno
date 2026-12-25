## 2026-12-25 · In-memory retrieval

Both Python 3.12 environments passed the focused import and pattern
checks. Ruff, formatting and mypy checks were run in development.
These runs used actual in-memory vector search and simulated model
responses and remote inputs. No live service was tested.

### 04_pdf.py

**Status:** PASS (offline)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/readers/04_pdf.py recipes.pdf --async`

**Description:** Ingested a generated recipe PDF with sync and async PDFReader, semantic splitting and Docling. Checked missing files and incompatible switches.

**Result:** The actual PDF reader and Chonkie passed text into Chroma. DoclingReader ran with a simulated converter. All four modes retrieved the expected passage.

---

### 05_markdown.py

**Status:** PASS (offline)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/readers/05_markdown.py --headings`

**Description:** Read the bundled coffee guide in the default and heading modes.

**Result:** The default produced one chunk and the heading mode produced 16. Both retrieved the cappuccino recipe. Unstructured imports used stand-ins that reject calls to its partitioning functions.

---

### 06_llms_txt.py

**Status:** PASS (offline)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/readers/06_llms_txt.py`

**Description:** Parsed a synthetic llms.txt response with a local guide, an external link and an optional section.

**Result:** The transport fixture received requests for the index and the allowed guide only. Chroma indexed two chunks and retrieved the guide.

---

### 07_youtube.py

**Status:** PASS (offline)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/readers/07_youtube.py`

**Description:** Extracted the video ID and indexed synthetic captions from a transcript API fixture.

**Result:** The retrieved text reached the agent. No video or audio was accessed.

---

## 2026-12-24 · Offline checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py` from the repository root to check safe imports. Paths below are relative to this folder.

The local file checks used cached openpyxl, aiofiles and pypdf. The web check used local fixtures with network access blocked.

### 01_documents.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The local CV produced one chunk and the workbook produced 14. The first product shown was Wireless Mouse.

---

### 02_data.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The inline inputs produced three CSV chunks including the header and two JSON records.

---

### 03_web.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** A simulated HTML response and a local PDF populated in-memory Qdrant with fixed embeddings. Both agent calls were intercepted. Live URLs and answers remain unverified.

---

### 08_website.py

**Status:** PASS (local, 2026-12-25)

**Description:** Read two HTML pages through WebsiteReader with a same-host link and a link to another host.

**Result:** The output included the two allowed URLs. The HTTP fixture received no request for the other host. DNS and HTTP were simulated. Verified with the development and demo interpreters with external connections blocked.

---

### 02_data.py

**Status:** PASS (local, 2026-12-25)

**Description:** Read the same two records from CSV and JSON bytes.

**Result:** Both readers printed both names. Used a cached aiofiles dependency. Verified with the development and demo interpreters with external connections blocked.

---
