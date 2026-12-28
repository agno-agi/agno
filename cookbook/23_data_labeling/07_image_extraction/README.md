# Image Extraction

Image → typed Pydantic object. Same shape as text extraction with image
input: descriptive attributes, OCR'd fields, structured metadata.

## Files

- `describe_scene.py` — image → typed scene attributes.
- `with_confidence.py` — adds per-field confidence.
- `ocr_fields.py` — extract text-heavy fields from an image (sign, receipt,
  product label).

## When to use

- Auto-cataloging product photos (color, style, type).
- Pre-filling form fields from a photo (receipt, business card).
- Generating searchable metadata for a media archive (see also
  [`09_image_extraction_to_vectordb/`](../09_image_extraction_to_vectordb/)).

If you only need a label, use
[`06_image_classification/`](../06_image_classification/). If you need pixel
regions, use [`08_image_bounding_boxes/`](../08_image_bounding_boxes/).

## Run

Install `agno google-genai httpx` and set `GOOGLE_API_KEY`. The scripts send public samples to Gemini and can incur charges. Run from the repository root.

```bash
python cookbook/23_data_labeling/07_image_extraction/describe_scene.py
python cookbook/23_data_labeling/07_image_extraction/with_confidence.py
python cookbook/23_data_labeling/07_image_extraction/ocr_fields.py
```

Compare the scene description with the version that adds confidence. Try a different public image with visible text in `ocr_fields.py`.
