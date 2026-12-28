# Test Log - 06_image_classification

## 2026-12-28 · Offline verification

All four scene choices passed. Both scripts stopped on failed runs and malformed output.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/06_image_classification/classify_scene.py` | PASS | 1 |
| `python cookbook/23_data_labeling/06_image_classification/multilabel.py` | PASS | 2 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `classify_scene.py` | PASS | 4 | Passed the supplied image to the agent with the expected output schema. |
| `multilabel.py` | PASS | 2 | Passed the supplied image to the agent with the expected output schema. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### classify_scene.py

**Status:** PASS

**Description:** Single-label scene-type classification with a Literal output schema (wildlife / landscape / sports / architecture / other) over four image URLs: a Google generative-AI wildlife sample, two gstatic webp gallery photos, and the agno-public Krakow basilica photo.

**Result:** All four images classified as expected: elephants/giraffes/zebras sunset -> `wildlife`, gstatic gallery/1.jpg -> `landscape`, gstatic gallery/2.jpg -> `sports`, krakow_mariacki.jpg -> `architecture`. Each run returned a validated `Classification` object; per-image latency 1.2-3.2s.

---

### multilabel.py

**Status:** PASS

**Description:** Multi-label scene tagging with a List[Literal] output schema over eight possible tags (outdoor, indoor, daytime, nighttime, people, vehicle, nature, architecture) on the Krakow basilica photo and the Google generative-AI wildlife sample.

**Result:** krakow_mariacki.jpg -> `['outdoor', 'nighttime', 'architecture']`; elephants/giraffes/zebras sunset -> `['outdoor', 'daytime', 'nature']`. Both tag sets coherent with image content; each run returned a validated `Tagging` object; per-image latency 2.8-5.6s.

---

### classify_scene.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/06_image_classification/classify_scene.py` twice in development and demo with placeholder bytes and simulated Gemini output.

**Result:** All four sample options selected distinct URLs and returned a scene label. No downloads or live model requests were made.

---
