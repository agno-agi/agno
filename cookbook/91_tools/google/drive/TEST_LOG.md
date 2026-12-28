# Test Log

## 28 December 2026 · Catalog paths

**PASS** Imported the following scripts with network access blocked and API keys unset in development and demo Python. Checked the guide links and command paths. No live services were tested.

[recent_spreadsheets.py](recent_spreadsheets.py).

## Drive examples

Ran each command in development and demo with isolated data and network access blocked. Scripted OpenAI responses and synthetic Google SDK results exercised the real Agno code. The development environment used the optional Google packages from demo. All imports were quiet and required no credentials. Verified read-only scopes. No real authorization, external calls or account changes.

### basic.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/drive/basic.py` with fixtures. List five recent Drive files or restrict the list to Google Sheets.

**Result:** Both modes excluded trash and limited results to five. Only one filtered the MIME type.

---

### file_search.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/drive/file_search.py` with fixtures. Turn Drive search results into typed PDF records without downloading files.

**Result:** Verified PDF filtering, typed metadata and a continuation warning.

---

### document_reader.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/drive/document_reader.py` with fixtures. Read the latest Google Doc and optionally summarize the first 8,000 characters.

**Result:** Exported text from the latest document. Only the first 8,000 characters reached the model in summary mode.

---

### folder_organizer.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/drive/folder_organizer.py` with fixtures. List root folders or explore one parent by ID.

**Result:** Verified root and selected parent queries. Rejected an invalid parent.

---

### shared_drive_search.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/drive/shared_drive_search.py` with fixtures. Search accessible drives for policy documents and flag incomplete results.

**Result:** Checked allDrives and shared-drive switches, incomplete results and absent owners.

---
