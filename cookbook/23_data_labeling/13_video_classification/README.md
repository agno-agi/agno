# Video Classification

Assign a clip-level label to a video. Same primitive as image
classification with the temporal dimension folded in - the model watches
the clip and emits one label for the whole thing.

## Files

- `classify_video.py` — single label per clip.
- `with_confidence.py` — adds confidence in the label.

## When to use

- Content moderation gates on user-uploaded clips.
- Pre-tagging stock footage by scene type.
- Routing security camera clips by event category.

For typed event/scene extraction with timestamps, use
[`14_video_extraction/`](../14_video_extraction/).

## Run

Install `agno google-genai httpx` and set `GOOGLE_API_KEY`. The scripts send public samples to Gemini and can incur charges. Run from the repository root.

```bash
python cookbook/23_data_labeling/13_video_classification/classify_video.py
python cookbook/23_data_labeling/13_video_classification/with_confidence.py
```

Despite the filename `sample_seaview.mp4`, this clip shows a scientist at a microscope. Look for labels such as `indoor` or `people`.
