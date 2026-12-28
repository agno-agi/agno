# Image Bounding Boxes

Detect objects in an image and return their bounding boxes. The model
emits normalized coordinates in `[0, 1]` so the result is resolution-
independent.

## Files

- `locate_subject.py` — detect one labeled object with a bounding box.
- `with_confidence.py` — adds per-box confidence.
- `multi_object.py` — detect multiple objects of multiple classes.

## When to use

- Pre-labeling for an object detection training set (human-in-the-loop
  refinement on top).
- Crop suggestions for product imagery.
- Coarse spatial routing (counting people, vehicles, defects).

For pixel-accurate masks, this primitive isn't the right tool - a
segmentation model is. For "is X in the image" without coordinates, use
[`06_image_classification/`](../06_image_classification/) with multilabel.

## Coordinate convention

Coordinates are normalized to the image dimensions:

- `x`, `y` = top-left corner, in `[0, 1]`
- `width`, `height` = box size, in `(0, 1]`

Multiply by the actual image width/height to get pixel coordinates.

## Run

Install `agno google-genai httpx` and set `GOOGLE_API_KEY`. These commands use remote samples and can incur charges. Run from the repository root.

All three scripts check that every box has positive area and fits inside the image. Compare the output with the multi-object version.

```bash
python cookbook/23_data_labeling/08_image_bounding_boxes/locate_subject.py
python cookbook/23_data_labeling/08_image_bounding_boxes/with_confidence.py
python cookbook/23_data_labeling/08_image_bounding_boxes/multi_object.py
```
