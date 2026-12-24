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
