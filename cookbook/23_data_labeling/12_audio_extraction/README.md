# Audio Extraction

Audio → typed Pydantic object. The model listens to a call, meeting, or
voicemail and lifts structured fields into a domain schema.

## Files

- `summarize_call.py` — generic call summary: caller intent, key topics, action.
- `meeting_notes.py` — meeting-shape schema: attendees, topics, action
  items.
- `call_summary.py` — customer support shape: issue, resolution, sentiment.

## When to use

- Populate a CRM from a sales call recording.
- Generate structured meeting minutes from a Zoom audio export.
- Build a training set of `(audio, structured_label)` pairs.

If you only need a transcript, use
[`11_audio_transcription/`](../11_audio_transcription/).

## Run

Install `agno google-genai requests` and set `GOOGLE_API_KEY`. The scripts send public samples to Gemini and can incur charges. Run from the repository root.

```bash
python cookbook/23_data_labeling/12_audio_extraction/summarize_call.py
python cookbook/23_data_labeling/12_audio_extraction/meeting_notes.py
python cookbook/23_data_labeling/12_audio_extraction/call_summary.py
```

Compare the fields the three schemas extract from the audio. Which ones require a real conversation to answer?
