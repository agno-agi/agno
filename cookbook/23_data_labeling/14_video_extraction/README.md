# Video Extraction

Video → typed Pydantic object. Pull events, scene descriptions, or
timestamped actions from a clip into a structured schema.

## Files

- `summarize_video.py` — clip-level summary plus a flat list of scenes.
- `scene_descriptions.py` — one structured description per detected scene.
- `action_timestamps.py` — actions or events with start/end times in
  seconds.

## When to use

- Indexing a video archive for search.
- Generating chapters / timestamps for a long-form recording.
- Building a `(video, structured_labels)` training set.

For a single clip-level label, use
[`13_video_classification/`](../13_video_classification/).

## Run

Install `agno google-genai httpx` and set `GOOGLE_API_KEY`. The scripts send public samples to Gemini and can incur charges. Run from the repository root.

```bash
python cookbook/23_data_labeling/14_video_extraction/summarize_video.py
python cookbook/23_data_labeling/14_video_extraction/scene_descriptions.py
python cookbook/23_data_labeling/14_video_extraction/action_timestamps.py
```

Despite the filename `sample_seaview.mp4`, this clip shows a scientist at a microscope. Compare the summary with the timed actions.
