# Test Log - 12_trainer_loader

## 28 December 2026

### [load_messages.py](load_messages.py), [validate_messages.py](validate_messages.py)

**Status:** PASS (offline)

**Description:** Read the checked-in conversation and a fresh export. Tested nine malformed or empty inputs.

**Result:** Both valid sources loaded the answer 5. The validator rejected the invalid cases.

See [run commands](README.md) and the [offline test setup](../TEST_LOG.md).

---

Tested 2026-07-20 with `OpenAIResponses(id="gpt-5.5", reasoning_effort="low")`.

### load_messages.py

**Status:** PASS

**Description:** Exported passing learning-zone attempts and loaded only their
message arrays, stopping before any training operation.

**Result:** `product-a` passed 3/6 (0.50) and `product-d` passed 6/6 (1.00).
The loader received three message arrays. No training was started or implied.

**Calibration:** The first task set (`product-a`, `product-b`, k=4) saturated at
4/4 on both rows. `product-b` was replaced with `product-d` and k was raised to
six before this PASS was recorded.

---

### validate_messages.py

**Status:** PASS

**Description:** Validated the portable SFT row keys, allowed roles, user and
final-assistant presence, and non-empty text content.

**Result:** `product-a` passed 1/4 (0.25) and `product-c` passed 4/4 (1.00).
The one exported passing row satisfied every loader-shape assertion. No training
was started.

---

### load_messages.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/22_environments/12_trainer_loader/load_messages.py` twice through the example entry point in development and demo.

**Result:** Both the supplied file and a fresh export printed the question and assistant reply.

---

### validate_messages.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/22_environments/12_trainer_loader/validate_messages.py` twice through the example entry point in development and demo.

**Result:** Both inputs passed. Nine invalid inputs were rejected, including an empty file, invalid JSON, missing roles, blank text and extra keys.

---
