# Test Log - 15_document_classification

## 2026-12-28 · Offline verification

Neither a failed run nor an unparsed response was printed as a classification.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/15_document_classification/classify_document.py` | PASS | 1 |
| `python cookbook/23_data_labeling/15_document_classification/with_confidence.py` | PASS | 1 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `classify_document.py` | PASS | 1 | Passed the configured document to the agent for classification. |
| `with_confidence.py` | PASS | 1 | Passed the configured document to the agent for classification. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### classify_document.py

**Status:** PASS

**Description:** Classifies a PDF (ThaiRecipes.pdf from agno-public S3) into one of {invoice, receipt, contract, spec_sheet, report, recipe, other} using a Literal-constrained Pydantic output_schema. Exercises File(url=...) PDF input and structured output on `google:gemini-3.5-flash`.

**Result:** Returned `Classification(label='recipe')` - correct label for the recipe PDF. This run: input=7449 tokens, output=6, duration 4.58s.

---

### with_confidence.py

**Status:** PASS

**Description:** Same classification task with an added `confidence` field (Literal high/medium/low) so downstream routing can escalate low-confidence documents. Exercises multi-field structured output over a PDF file input.

**Result:** Returned `Classification(label='recipe', confidence='high')` - correct label with high confidence. This run: input=7468 tokens, output=19, duration 3.03s.

---
