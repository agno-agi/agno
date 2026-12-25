# Test Log

### basic.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/google/gmail/basic.py`. List unread subjects with read-only access. Check that only subjects reach the model with `--summarize`.

**Result:** Both environments used a simulated browser, Google API and streamed model responses. Verified empty results, errors, removal of temporary credentials and preservation of an existing token file. No live authorization or model calls.

---

## Gmail examples

Ran each command in development and demo with isolated data and network access blocked. Scripted OpenAI responses and synthetic Google SDK results exercised the real Agno code. The development environment used the optional Google packages from demo. All imports were quiet and required no credentials. Checked the default, declined and confirmed cases for each write mode. Only confirmed runs issued simulated write requests. No real authorization, external calls or account changes.

### action_items.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/gmail/action_items.py` with fixtures. Extract owners and deadlines from the latest project thread.

**Result:** Verified the thread search, ID and full conversation input. A missing thread stopped the example.

---

### daily_digest.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/gmail/daily_digest.py` with fixtures. Categorize a day of Gmail messages by urgency and topic.

**Result:** Verified a one-day Gmail query, result limit and parsed digest.

---

### draft_reply.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/gmail/draft_reply.py` with fixtures. Prepare a reply to a project update and optionally save a Gmail draft.

**Result:** The most recent incoming update was previewed. Verified cancellation and the draft payload. No send endpoint was called.

---

### followup_tracker.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/gmail/followup_tracker.py` with fixtures. Find sent threads waiting over three days and preview a follow-up.

**Result:** An older sent message produced a suggestion. An incoming last message stopped the run. Verified cancellation and the draft payload. No send endpoint was called.

---

### inbox_triage.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/gmail/inbox_triage.py` with fixtures. Carry a preference into a second inbox session with temporary user memory.

**Result:** The second session included the saved preference. Only subjects reached the triage model.

---
