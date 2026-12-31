# Gemini Decisions test log

## 2026-12-28 · Decision requests

**PASS** — Used both development and demo interpreters. Verified request construction and result handling with scripted HTTP responses. No live service calls.

- [basic.py](basic.py) used the Gemini Decisions endpoint with a Google API key header. Both sync and async paths sent three questions in a single request and printed the probabilities and rating.

## Earlier live checks on the previous scripts

### basic.py

**Status:** PASS

**Description:** Ticket triage on the Gemini Decisions API (`gemini-decision-1`), sync and async, against the live API.

**Result:** Returned urgent=True (p=0.99), area=technical and severity=Outage (score 1.93).

---
