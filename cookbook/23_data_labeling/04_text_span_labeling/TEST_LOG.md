# Test Log - 04_text_span_labeling

## 2026-12-28 · Offline verification

The span and redaction examples ran with scripted entities. No real personal data was used.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/04_text_span_labeling/locate_entities.py` | PASS | 1 |
| `python cookbook/23_data_labeling/04_text_span_labeling/pii_redaction.py` | PASS | 1 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `locate_entities.py` | PASS | 1 | Processed structured spans and rejected an invalid result. |
| `pii_redaction.py` | PASS | 1 | Processed structured spans and rejected an invalid result. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### locate_entities.py

**Status:** PASS

**Description:** NER over a short sentence using an output_schema of (text, label) pairs with labels PERSON, ORG, LOCATION, DATE; character offsets are computed in Python via `text.find()` rather than by the model.

**Result:** Five entities returned with correct offsets: DATE 'March 3rd' (3-12), PERSON 'Sarah Johnson' (14-27), ORG 'Acme Corp' (33-42), LOCATION 'Berlin' (70-76), ORG 'Lumen Labs' (84-94). Run took about 2.9s.

---

### pii_redaction.py

**Status:** PASS

**Description:** PII span detection (email, phone, ssn, credit_card, person_name) followed by a Python find-and-replace redaction step that substitutes each span with a [TYPE] token.

**Result:** All four PII items detected: person_name 'Jane Doe', phone '415-555-0199', email 'jane.doe@example.com', credit_card '4242 4242 4242 4242'. Redacted output: "Customer [PERSON_NAME] called from [PHONE] about her order. She asked us to email [EMAIL] with the receipt. Card on file ends [CREDIT_CARD]." Run took about 2.9s.

---

### locate_entities.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/04_text_span_labeling/locate_entities.py` twice in development and demo with scripted Responses API outputs.

**Result:** The Berlin offsets sliced the original input correctly. A fabricated entity was skipped. A simulated provider rejection also propagated.

---

### pii_redaction.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/04_text_span_labeling/pii_redaction.py` twice in development and demo with scripted Responses API outputs.

**Result:** All four synthetic details were absent from the displayed draft. The script printed the label names.

---
