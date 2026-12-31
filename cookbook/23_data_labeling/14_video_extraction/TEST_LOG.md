# Test Log - 14_video_extraction

## 2026-12-28 · Offline verification

All three scripts rejected missing video, failed runs and malformed results.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/14_video_extraction/action_timestamps.py` | PASS | 1 |
| `python cookbook/23_data_labeling/14_video_extraction/scene_descriptions.py` | PASS | 1 |
| `python cookbook/23_data_labeling/14_video_extraction/summarize_video.py` | PASS | 1 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `action_timestamps.py` | PASS | 1 | Extracted structured fields from placeholder video bytes. A simulated HTTP 404 stopped the run before inference. |
| `summarize_video.py` | PASS | 1 | Extracted structured fields from placeholder video bytes. A simulated HTTP 404 stopped the run before inference. |
| `scene_descriptions.py` | PASS | 1 | Extracted structured fields from placeholder video bytes. A simulated HTTP 404 stopped the run before inference. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### action_timestamps.py

**Status:** PASS

**Description:** Extracts an `Events` list from sample_seaview.mp4, each `Event` with an action name and start/end times in seconds. Exercises structured output (`output_schema`) over raw video bytes with Gemini.

**Result:** One event returned: `action='A scientist looking into a microscope'`, `start_seconds=0.0`, `end_seconds=9.0`. Timestamps monotonic and within the clip. Model call took ~6.8s (726 input / 54 output tokens).

---

### summarize_video.py

**Status:** PASS

**Description:** Extracts a `VideoSummary` (overall summary, dominant subject, ordered scene phrases) from sample_seaview.mp4. Exercises clip-level summarization with a typed schema.

**Result:** `dominant_subject='Female scientist'`; two-sentence summary of a scientist in protective gear examining a sample through a microscope under blue and warm lighting; 3 scene phrases returned (side view at microscope, close-up adjusting focus, continued observation). Model call took ~7.6s (733 input / 117 output tokens).

---

### scene_descriptions.py

**Status:** PASS

**Description:** Extracts a `ScenesDocument` from sample_seaview.mp4, one `Scene` per detected scene with name, description, and up to five visible objects. Exercises per-scene structured indexing output.

**Result:** One scene returned: `name='Scientific Microscope Examination'` with a detailed description and 5 visible objects (`microscope`, `scientist`, `protective suit`, `safety glasses`, `gloves`). Model call took ~7.5s (726 input / 102 output tokens).

---
