# Test Log - 09_image_extraction_to_vectordb

## 2026-12-28 · Offline verification

Two runs with local LanceDB each indexed three sample descriptions and returned two hits per search. Each temporary index disappeared on exit. Embeddings were simulated.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/09_image_extraction_to_vectordb/search_descriptions.py` | PASS | 3 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `search_descriptions.py` | PASS | 3 | Indexed three descriptions with a stand-in. Two additional runs used real temporary LanceDB storage with fixed vectors, returned two hits per query and removed the index afterward. |

Tested 2026-07-18 against `gemini-3.5-flash` + `gemini-embedding-001` (embedder), agno 2.7.4.

### search_descriptions.py

**Status:** PASS

**Description:** End-to-end labeling pipeline run from a clean slate (tmp/lancedb/ deleted before the run). An agent extracts a structured `ImageDescription` (subject, setting, mood, key_objects) from three image URLs (Krakow basilica, fjord, savanna wildlife), the descriptions are flattened to searchable strings, embedded with `GeminiEmbedder`, inserted into a fresh LanceDb table (`data_labeling_images`, `SearchType.vector`), and two natural-language queries are run against the index. Exercised without `tantivy` installed - vector search does not need it.

**Result:** All three extractions succeeded with well-formed structured output (e.g. Krakow: subject "St. Mary's Basilica framed by the arches of the Cloth Hall", mood "Magical and serene"; savanna: subject "A diverse group of African wildlife, including elephants, giraffes, zebras, and a crocodile, gathered at a watering hole"). 3 documents inserted. Query "a historic city at night" returned the Krakow basilica as top hit; "wildlife on the savanna" returned the elephants/giraffes/zebras scene as top hit. Each extraction took roughly 2.7-4.8s.

---
