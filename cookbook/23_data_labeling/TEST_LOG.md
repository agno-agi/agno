# Data labeling verification

## 2026-12-24 · Offline migration checks

All 81 Python modules imported without credentials, network access or file writes. The 75 numbered examples ran in a temporary copy. The two local curation examples also ran directly without substitutes. The other 73 used scripted agent responses. Placeholder bytes stood in for media. These checks exercise control flow and schemas. They do not establish model accuracy, provider availability or pricing.

| Check | Status | Result |
| --- | --- | --- |
| Numbered examples | PASS | 616 simulated agent calls, 13 simulated downloads and 40 additional failure cases. The five-model jury used a substitute for the unavailable Mistral SDK. |
| [Image index](_09_image_extraction_to_vectordb/TEST_LOG.md) | PASS | The demo run used an in-memory stand-in. Two additional runs used real local LanceDB with simulated embeddings. |
| [Image Search](image_search/TEST_LOG.md) | PASS | The app served its UI and handled gallery, search, ingest and status requests in process. Two invalid inputs failed without clearing the index. |
| Focused framework tests | PASS | 138 tests covering workflow steps, parallel execution, knowledge status, calculator tools and LanceDB. Two warnings concerned deprecated LanceDB indexing calls. |

Each topic's test log lists the individual examples. The browser UI, PostgreSQL with pgvector, external downloads and live model requests remain unverified.
