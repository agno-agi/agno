# Test Log - 11_audio_transcription

## 2026-12-28 · Offline verification

The sample formats matched the MP3 and WAV URLs. All three scripts stopped on missing media, failed runs or malformed output.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/11_audio_transcription/transcribe_audio.py` | PASS | 1 |
| `python cookbook/23_data_labeling/11_audio_transcription/with_diarization.py` | PASS | 1 |
| `python cookbook/23_data_labeling/11_audio_transcription/with_timestamps.py` | PASS | 1 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `transcribe_audio.py` | PASS | 1 | Transcribed placeholder audio bytes. A simulated HTTP 404 stopped the run before inference. |
| `with_diarization.py` | PASS | 1 | Transcribed placeholder audio bytes. A simulated HTTP 404 stopped the run before inference. |
| `with_timestamps.py` | PASS | 1 | Transcribed placeholder audio bytes. A simulated HTTP 404 stopped the run before inference. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### transcribe_audio.py

**Status:** PASS

**Description:** Verbatim transcript of `QA-01.mp3` (English family Q&A clip) into a flat `Transcript` schema with a single `text` field.

**Result:** Full clean transcript returned, starting "How many people are there in your family? There are five people in my family..." and ending "...My mom always prepares delicious meals for us." Tokens: input=1949, output=1488; duration 8.23s.

---

### with_diarization.py

**Status:** PASS

**Description:** Transcript of `sample_conversation.wav` split into speaker turns via the `DiarizedTranscript` schema, with generic speaker identifiers.

**Result:** Five turns returned alternating between exactly two speakers, labeled consistently as "Speaker A" and "Speaker B" (A opens with "Hello, Liam, hey..." and closes with "...Thanks for the encouragement."). No invented names. Duration 3.38s.

---

### with_timestamps.py

**Status:** PASS

**Description:** Transcript of `QA-01.mp3` split into sentence-level segments with start/end times in seconds via the `TimedTranscript` schema.

**Result:** 25 segments returned from 0.0 to 116.0 with monotonically non-decreasing times, e.g. [0.0, 2.1] "How many people are there in your family?". Known model quirk observed: past the one-minute mark the model flattens mm:ss into decimal (59.3 jumps to 103.3, i.e. 1:03.3 read as 103.3 seconds), so absolute values after 60s are inflated while ordering stays correct.

---

### transcribe_audio.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/11_audio_transcription/transcribe_audio.py` twice in development and demo with placeholder bytes and simulated Gemini output.

**Result:** The request contained the expected audio type and printed the sample transcript. A simulated 404 stopped before the model call. No downloads or live model requests were made.

---
