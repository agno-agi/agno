# Test Log - 10_audio_classification

## 2026-12-28 · Offline verification

Both scripts passed MP3 bytes as audio/mpeg. A missing sample stopped each script before classification.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/10_audio_classification/classify_audio.py` | PASS | 1 |
| `python cookbook/23_data_labeling/10_audio_classification/with_confidence.py` | PASS | 1 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `classify_audio.py` | PASS | 1 | Classified placeholder audio bytes. A simulated HTTP 404 stopped the run before inference. |
| `with_confidence.py` | PASS | 1 | Classified placeholder audio bytes. A simulated HTTP 404 stopped the run before inference. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### classify_audio.py

**Status:** PASS

**Description:** Downloads an mp3 clip (QA-01.mp3 from the agno-public S3 bucket) and asks a Gemini agent with an `output_schema` to assign a single language label from a closed Literal set (english, spanish, french, german, mandarin, hindi, other).

**Result:** Returned `Classification(language='english')`. Single model call, 1921 input / 6 output tokens, 2.36s.

---

### with_confidence.py

**Status:** PASS

**Description:** Same language-identification task on the same clip, with the schema extended by a `confidence` Literal field (high, medium, low) and instructions defining each confidence tier for downstream routing.

**Result:** Returned `Classification(language='english', confidence='high')`. Single model call, 1965 input / 12 output tokens, 1.67s.

---
