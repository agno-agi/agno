# Audio Transcription

Speech-to-text on an audio clip. The simplest labeling primitive in the
audio family: input is raw audio, output is a typed transcript.

## Files

- `basic.py` — flat transcript string.
- `with_diarization.py` — segments labeled with a speaker identifier.
- `with_timestamps.py` — segments with start/end timing in seconds.

## When to use

- Building a training set for ASR fine-tuning.
- Pre-filling a CRM with call transcripts before human cleanup.
- Generating searchable text for an audio archive.

For typed call/meeting fields rather than a raw transcript, see
[`_12_audio_extraction/`](../_12_audio_extraction/).

## Run

Install `agno google-genai httpx` and set `GOOGLE_API_KEY`. These commands use remote samples and can incur charges. Run from the repository root.

The basic script downloads a spoken MP3 sample and sends it to Gemini. Look for the words in the recording. Compare with the speaker turns variant.

```bash
python cookbook/23_data_labeling/_11_audio_transcription/basic.py
python cookbook/23_data_labeling/_11_audio_transcription/with_diarization.py
python cookbook/23_data_labeling/_11_audio_transcription/with_timestamps.py
```
