# Test Log - 01_text_classification

## 2026-12-28 · Offline verification

The scripts returned typed sentiment labels for all reviews. A provider failure stopped the first script.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/01_text_classification/review_sentiment.py` | PASS | 3 |
| `python cookbook/23_data_labeling/01_text_classification/with_confidence.py` | PASS | 3 |
| `python cookbook/23_data_labeling/01_text_classification/with_rationale.py` | PASS | 2 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `review_sentiment.py` | PASS | 3 | Classified the sample reviews and printed each result. |
| `with_confidence.py` | PASS | 3 | Classified the sample reviews and printed each result. |
| `with_rationale.py` | PASS | 2 | Classified the sample reviews and printed each result. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### review_sentiment.py

**Status:** PASS

**Description:** Sentiment classification (positive/negative/neutral) over three product reviews using an output_schema with a single Literal label field.

**Result:** All three samples classified as expected: "I love this product, fantastic quality and fast shipping." -> positive; "Broken on arrival, total waste of money." -> negative; "It works as described, nothing special." -> neutral.

---

### with_confidence.py

**Status:** PASS

**Description:** Same task as review_sentiment.py with an extra `confidence` field (high/medium/low) on the output, to support routing low-confidence labels to a human queue.

**Result:** Confidence tracked ambiguity as intended: "Best purchase of my life, life-changing!" -> positive/high; "It's fine I guess." -> neutral/medium; "Yeah right, this thing is 'amazing'." (sarcasm) -> negative/low.

---

### with_rationale.py

**Status:** PASS

**Description:** Same task with a free-text `rationale` field alongside each label; instructions ask the model to quote or paraphrase the deciding words.

**Result:** Both labels correct with rationales citing the deciding phrases: "Shipping was fast but the product itself fell apart in a week." -> negative ("...the product quickly fell apart within a week"); "Better than expected, will buy again." -> positive (quotes 'Better than expected' and 'will buy again').

---

### review_sentiment.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/01_text_classification/review_sentiment.py` twice in development and demo with scripted Responses API outputs.

**Result:** All three reviews produced a typed sentiment label. A simulated provider rejection also propagated.

---

### with_confidence.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/01_text_classification/with_confidence.py` twice in development and demo with scripted Responses API outputs.

**Result:** Three labels included a confidence value.

---

### with_rationale.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/01_text_classification/with_rationale.py` twice in development and demo with scripted Responses API outputs.

**Result:** Both responses included a rationale.

---
