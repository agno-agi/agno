# TEST_LOG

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
