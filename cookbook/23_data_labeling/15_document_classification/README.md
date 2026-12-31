# Document Classification

Assign a document-type label to a (potentially multipage) PDF: invoice,
receipt, contract, spec sheet, report, recipe, etc.

## Files

- `classify_document.py` — single label per PDF.
- `with_confidence.py` — adds confidence in the label.

## When to use

- Routing inbound documents to the right downstream pipeline (an invoice
  goes to AP, a contract to legal review, a recipe to a content team).
- Coarse pre-filtering before a heavier extraction pipeline runs.

If you want fields rather than a label, use
[`16_document_extraction/`](../16_document_extraction/).

## Run

Install `agno google-genai httpx` and set `GOOGLE_API_KEY`. The scripts send public samples to Gemini and can incur charges. Run from the repository root.

```bash
python cookbook/23_data_labeling/15_document_classification/classify_document.py
python cookbook/23_data_labeling/15_document_classification/with_confidence.py
```

Compare the predicted document type with the version that also reports confidence.
