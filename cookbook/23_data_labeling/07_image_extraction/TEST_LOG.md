# Test Log - 07_image_extraction

## 2026-12-28 · Offline verification

All three scripts stopped on failed runs and unstructured responses.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/07_image_extraction/describe_scene.py` | PASS | 1 |
| `python cookbook/23_data_labeling/07_image_extraction/ocr_fields.py` | PASS | 1 |
| `python cookbook/23_data_labeling/07_image_extraction/with_confidence.py` | PASS | 1 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `describe_scene.py` | PASS | 1 | Passed the image to the agent and printed the extracted fields. |
| `ocr_fields.py` | PASS | 1 | Passed the image to the agent and printed the extracted fields. |
| `with_confidence.py` | PASS | 1 | Passed the image to the agent and printed the extracted fields. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### describe_scene.py

**Status:** PASS

**Description:** Extracts a typed `Scene` (subject, setting, time_of_day, dominant_colors, notable_objects) from a photo of Krakow's St. Mary's Basilica via `output_schema` on a Gemini agent.

**Result:** Returned `Scene(subject="St. Mary's Basilica viewed through the arches of the Cloth Hall in Kraków", setting='outdoor', time_of_day='dawn_or_dusk', dominant_colors=['blue', 'yellow', 'beige'])` with five notable_objects including "Sukiennice (Cloth Hall) arches" and "Adam Mickiewicz Monument". Run took 6.9s, 1249 total tokens.

---

### ocr_fields.py

**Status:** PASS

**Description:** OCRs a text-heavy image (the Agno intro graphic) into a typed `SignReading` with primary_text, secondary_text list, and color_scheme.

**Result:** Returned `primary_text='What is Agno'`, eight secondary_text entries in reading order (from 'Introduction' through 'Level 5: Agentic Workflows with state and determinism.'), and `color_scheme='Black, White, Red'`. Run took 2.4s, 1246 total tokens.

---

### with_confidence.py

**Status:** PASS

**Description:** Same scene-extraction task with per-field `ConfidentStr` / `ConfidentList` wrappers, using a fjord landscape photo from the gstatic gallery.

**Result:** All five fields populated with `confidence='high'`; subject value 'A deep fjord valley with a river flowing between steep, green mountains', dominant_colors ['blue', 'green', 'grey', 'brown'], notable_objects ['fjord', 'mountains', 'rocky peak', 'valley', 'river']. Nested wrappers deserialized into the Pydantic models correctly. Run took 3.3s, 1332 total tokens.

---
