# Test Log - 02_text_multilabel_classification

## 2026-12-28 · Offline verification

The fixtures produced multiple aspect labels, hierarchical tags and per-tag confidence.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/02_text_multilabel_classification/hierarchical.py` | PASS | 2 |
| `python cookbook/23_data_labeling/02_text_multilabel_classification/tag_aspects.py` | PASS | 3 |
| `python cookbook/23_data_labeling/02_text_multilabel_classification/with_confidence.py` | PASS | 3 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `tag_aspects.py` | PASS | 3 | Applied the multi-label schema to sample text. |
| `hierarchical.py` | PASS | 2 | Applied the multi-label schema to sample text. |
| `with_confidence.py` | PASS | 3 | Applied the multi-label schema to sample text. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### tag_aspects.py

**Status:** PASS

**Description:** Tags three restaurant reviews with any subset of {food, service, value, atmosphere, cleanliness} using an output_schema with a List[Literal] field.

**Result:** All three runs returned valid Tagging objects. "Pasta was excellent and our server was attentive. A bit pricey but worth it." -> tags=['food', 'service', 'value']; "Place was filthy. Floors sticky, bathroom unusable." -> tags=['cleanliness']; "Came for the vibes, stayed for the cocktails. The space is gorgeous." -> tags=['food', 'atmosphere'] (cocktails counted under food).

---

### hierarchical.py

**Status:** PASS

**Description:** Tags two news snippets with parent/child pairs from a two-level taxonomy (parent constrained to a Literal of 5 topics, child free-text subtopic).

**Result:** Fed/markets snippet -> [business/markets, tech/ai, tech/hardware]; Manchester United snippet -> [sports/football]. All parents valid Literal values, children are sensible subtopics.

---

### with_confidence.py

**Status:** PASS

**Description:** Same aspect-tagging task with a per-tag confidence field (high/medium/low Literal) on three reviews including one deliberately vague input.

**Result:** "Pasta was excellent and the server brought refills without asking." -> food/high, service/high; "Not sure I'd come back. Something was off." -> atmosphere/low, food/low, service/low (this run tagged the vague review with three low-confidence guesses rather than an empty list); "Cocktails were $22. The room is loud. Food was fine." -> food/high, atmosphere/high, value/high.

---

### tag_aspects.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/02_text_multilabel_classification/tag_aspects.py` twice in development and demo with scripted Responses API outputs.

**Result:** Three reviews produced lists of allowed aspects.

---

### hierarchical.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/02_text_multilabel_classification/hierarchical.py` twice in development and demo with scripted Responses API outputs.

**Result:** Both news examples returned typed parent and child topics.

---

### with_confidence.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/02_text_multilabel_classification/with_confidence.py` twice in development and demo with scripted Responses API outputs.

**Result:** Each tag included its own confidence.

---
