# OpenAI Decisions test log

## 2026-12-28 · Decision requests

**PASS** — Used the development interpreter with OpenAI 3.76.1. The demo SDK predates Decisions, so only the model-level refusal tests ran there. Verified request construction and result handling with scripted HTTP responses. No live service calls.

- [basic.py](basic.py) used the Decisions endpoint with three named questions. Sync and async each sent one request.
- [schema.py](schema.py) filled a typed ticket, rejected a refused severity by default and accepted it as `None` with `--allow-refusals`. A refused team still stopped the script. Verified both clients and one request per invocation.

## Earlier live checks on the previous scripts

### basic.py

**Status:** PASS

**Description:** Ticket triage on OpenAI's Decisions API (`gpt-6-luna`, `openai` 3.26.0), sync and async, against the live API.

**Result:** Returned urgent=True, area=technical and a severity score of 1.85, with per-option probabilities.

---

### schema.py

**Status:** PASS

**Description:** Passes a pydantic `Ticket` model to `decide()` and `adecide()` on `gpt-6-luna` against the live API, then repeats the call with `allow_refusals=True`.

**Result:** `result.output` was `urgent=True area='technical' severity=2`, with the probabilities still readable on the result. No question was refused.

---
