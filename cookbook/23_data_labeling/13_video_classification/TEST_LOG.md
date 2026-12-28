# Test Log - 13_video_classification

## 2026-12-28 · Offline verification

Both examples passed video bytes and stopped on a missing clip, failed run or invalid label.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/13_video_classification/classify_video.py` | PASS | 1 |
| `python cookbook/23_data_labeling/13_video_classification/with_confidence.py` | PASS | 1 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `classify_video.py` | PASS | 1 | Classified placeholder video bytes. A simulated HTTP 404 stopped the run before inference. |
| `with_confidence.py` | PASS | 1 | Classified placeholder video bytes. A simulated HTTP 404 stopped the run before inference. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### classify_video.py

**Status:** PASS

**Description:** Downloads `sample_seaview.mp4` from agno-public S3 and runs single-label closed-set classification (`scene_type` Literal with 7 options) via `output_schema` on Gemini with native video input.

**Result:** Returned `Classification(scene_type='indoor')`. Run took 9.8s (677 input / 10 output tokens, 313 reasoning). Note: despite the filename, the clip shows a scientist at a microscope in a lab, so `indoor` is correct.

---

### with_confidence.py

**Status:** PASS

**Description:** Same clip and label set, with an added `confidence` Literal field (`high`/`medium`/`low`) and instructions defining each confidence tier.

**Result:** Returned `Classification(scene_type='people', confidence='high')`. Run took 9.0s (724 input / 15 output tokens, 304 reasoning). Model picks a different valid label than classify_video.py — both `indoor` and `people` fit a person working in a lab.

---
