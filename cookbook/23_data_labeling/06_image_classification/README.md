# Image Classification

Assign a label to an image. Same shape as text classification - input is an
image, output is one or more labels from a closed set.

## Files

- `classify_scene.py` — single label per image.
- `multilabel.py` — any subset of N tags per image.

## When to use

- Routing user-uploaded photos by content type.
- Pre-tagging a media library before manual cleanup.
- Quality / NSFW gates before ingest.

If you want to extract structured fields rather than labels (color, brand,
text on the image), use [`07_image_extraction/`](../07_image_extraction/).

## Run

Install `agno google-genai httpx` and set `GOOGLE_API_KEY`. These commands use remote samples and can incur charges. Run from the repository root.

The basic script labels one public image per run. Try `--sample krakow` to change the scene, or choose `gallery1` or `gallery2`. Look for a single label.

```bash
python cookbook/23_data_labeling/06_image_classification/classify_scene.py
python cookbook/23_data_labeling/06_image_classification/multilabel.py
```
