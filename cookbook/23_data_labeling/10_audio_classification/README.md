# Audio Classification

Assign a label to an audio clip. Same primitive as text classification
with audio input.

## Files

- `classify_audio.py` — single label per clip (language identification).
- `with_confidence.py` — adds confidence in the label.

## When to use

- Language routing in a multilingual voicemail system.
- Genre tagging for a music library.
- Emotion / tone gating in customer support audio.

## Models

Uses Gemini for native audio input. Swap the `model="google:gemini-3.5-flash"`
string for an audio-capable model from another provider if needed.

## Run

Install `agno google-genai requests` and set `GOOGLE_API_KEY`. The scripts send public samples to Gemini and can incur charges. Run from the repository root.

```bash
python cookbook/23_data_labeling/10_audio_classification/classify_audio.py
python cookbook/23_data_labeling/10_audio_classification/with_confidence.py
```

Compare the language label with the confidence version on the same clip.
