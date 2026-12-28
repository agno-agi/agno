## 2026-12-24 · Offline import and cleanup checks

## 28 December 2026 · Current filtering lesson

**PASS** The introductory link resolves to ../../02_building_blocks/filtering.py. The repository-wide path check found no missing local file targets in the cookbook READMEs, style guide or docs index. No archived script was run.

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. These checks use stand-ins for providers. They verify
script behavior without running a live database, embedding or model request.
Paths below are relative to this folder.

### filtering_elasticsearch.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---
