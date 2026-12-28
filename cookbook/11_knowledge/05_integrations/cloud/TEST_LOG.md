# Cloud checks

## 28 December 2026 · Named lessons

### aws_s3.py, azure_blob.py, azure_sas.py, google_cloud_storage.py, sharepoint_files.py, multi_source.py

**Status:** PASS (offline)

**Description:** Exercise missing paths, empty folder requests and temporary S3 staging with provider stand-ins.

**Result:** All five path guards ran and the temporary staging checks passed without touching the original input. No cloud API was called.

## 2026-12-24 · Offline checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py` from the repository root to check safe imports. Paths below are relative to this folder.

Checks used the actual loaders and in-memory Qdrant with simulated downloads and fixed embeddings. No live providers, credentials or paid calls were used.

### aws_s3.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Two runs indexed a simulated S3 object and left a same-named local file intact. A simulated exception also restored the working directory.

---

### azure_blob.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Service principal configuration loaded a simulated blob and a folder in separate runs.

---

### azure_sas.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** SAS configuration loaded a simulated blob and a folder in separate runs.

---

### google_cloud_storage.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** A simulated blob and a prefix both returned the expected text. The loader warns that folder support is limited.

---

### sharepoint_files.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** A simulated Graph file response and a folder listing both produced a search result.

---

### github_repository.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Two runs returned both repository names from simulated GitHub README downloads.

---

### multi_source.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Two runs returned both GitHub and S3 excerpts. A simulated S3 failure left the original file intact.

---
