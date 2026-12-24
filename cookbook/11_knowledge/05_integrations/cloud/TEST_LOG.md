## 2026-12-24 · Offline checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py` from the repository root to check safe imports. Paths below are relative to this folder.

Checks used the actual loaders and in-memory Qdrant with simulated downloads and fixed embeddings. No live providers, credentials or paid calls were used.

### 01_aws.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Two runs indexed a simulated S3 object and left a same-named local file intact. A simulated exception also restored the working directory.

---

### 02_azure.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Service principal configuration loaded a simulated blob and a folder in separate runs.

---

### 02_azure_sas.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** SAS configuration loaded a simulated blob and a folder in separate runs.

---

### 03_gcp.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** A simulated blob and a prefix both returned the expected text. The loader warns that folder support is limited.

---

### 04_sharepoint.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** A simulated Graph file response and a folder listing both produced a search result.

---

### 05_github_dynamic_repo.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Two runs returned both repository names from simulated GitHub README downloads.

---

### 06_multi_source.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Two runs returned both GitHub and S3 excerpts. A simulated S3 failure left the original file intact.

---
