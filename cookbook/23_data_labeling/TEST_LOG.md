# Data labeling verification

## 2026-12-28 · Offline verification

| Check | Status | Observed |
| --- | --- | --- |
| [Review labels](00_quickstart/TEST_LOG.md) | PASS | One label accepted and two sent for review. The batch runner selected only this script by default. |
| Chapter imports | PASS | 84 Python files loaded without credentials, network requests or file writes. |
| Sections 00–27 | PASS | 76 scripts ran in a temporary copy. Five ran without a model. The rest used 554 simulated calls and 13 simulated media downloads. |
| Failed inputs | PASS | 40 schema, download, workflow and jury cases. A separate 52 cases checked failed and malformed responses for 26 media scripts. |
| [Curation](22_dataset_curation/TEST_LOG.md) and [resuming](26_scale_out/TEST_LOG.md) | PASS | An incomplete review preserved earlier output. A repeat batch reused all 30 labels. Invalid checkpoints stopped before labeling. |
| [Image search](28_image_search/TEST_LOG.md) | PASS | The in-process gallery indexed two images and skipped both on a second run. |
| Chapter paths | PASS | All 77 entry points passed pattern and command checks. Both historical names resolved for 82 Python files. The pinned documentation index matched. |

Run the focused regressions with `python -m pytest cookbook/scripts/tests/test_data_labeling_examples.py cookbook/scripts/tests/test_agreement_metrics.py`. Individual section logs list script commands and fixture results.

No live model, price, download, browser or PostgreSQL behavior was verified.

## 2026-12-24 · Offline migration checks

All 81 Python modules imported without credentials, network access or file writes. The 75 numbered examples ran in a temporary copy. The two local curation examples also ran directly without substitutes. The other 73 used scripted agent responses. Placeholder bytes stood in for media. These checks exercise control flow and schemas. They do not establish model accuracy, provider availability or pricing.

| Check | Status | Result |
| --- | --- | --- |
| Numbered examples | PASS | 616 simulated agent calls, 13 simulated downloads and 40 additional failure cases. The five-model jury used a substitute for the unavailable Mistral SDK. |
| [Image index](09_image_extraction_to_vectordb/TEST_LOG.md) | PASS | The demo run used an in-memory stand-in. Two additional runs used real local LanceDB with simulated embeddings. |
| [Image Search](28_image_search/TEST_LOG.md) | PASS | The app served its UI and handled gallery, search, ingest and status requests in process. Two invalid inputs failed without clearing the index. |
| Focused framework tests | PASS | 138 tests covering workflow steps, parallel execution, knowledge status, calculator tools and LanceDB. Two warnings concerned deprecated LanceDB indexing calls. |

Each topic's test log lists the individual examples. The browser UI, PostgreSQL with pgvector, external downloads and live model requests remain unverified.
