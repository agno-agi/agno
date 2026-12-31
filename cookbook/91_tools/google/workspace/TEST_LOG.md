# Test Log

## Workspace examples

Ran each command in development and demo with isolated data and network access blocked. Scripted OpenAI responses and synthetic Google SDK results exercised the real Agno code. The development environment used the optional Google packages from demo. All imports were quiet and required no credentials. Verified read-only scopes. No real authorization, external calls or account changes.

### document_workflow.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/workspace/document_workflow.py` with fixtures. Search Drive and read a recent spreadsheet or presentation with shared authorization.

**Result:** The shared configuration registered Drive and only the selected reader before lookup. Both readers used the returned Drive ID.

---

### meeting_prep.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/workspace/meeting_prep.py` with fixtures. Match the next meeting’s guests to recent email threads.

**Result:** Verified guest email filtering, RSVP inclusion and retrieval of a matching thread.

---

### multi_toolkit.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/workspace/multi_toolkit.py` with fixtures. Combine recent messages, calendar events and Drive files in one briefing.

**Result:** All three readers shared a configuration. Only names and titles reached the model.

---

### service_account.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/workspace/service_account.py` with fixtures. Read Gmail and Calendar with an explicitly delegated service account.

**Result:** Confirmed noninteractive delegation settings and local output only. No actual key was read.

---
