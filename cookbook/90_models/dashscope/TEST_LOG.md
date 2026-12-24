# TEST_LOG

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

## 2026-12-24 · Media and files

[Offline checks](../TEST_LOG.md) imported each script and ran its main block with network access blocked. The real provider model class was available. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent_bytes.py` | PASS | Checked image bytes in the agent input. |
| `thinking_agent.py` | PASS | Checked image path in the agent input. |

### 2026-12-24 · `knowledge_tools.py`

**PASS** for [offline execution checks](../TEST_LOG.md#2026-12-24--import-safety-and-reruns). No requests on import. A real hybrid LanceDB search through KnowledgeTools returned both the seating capacity and projector notes using substitute embeddings. The initial run, rerun and a simulated model failure used distinct temporary indexes. All three were removed. Live requests remain unverified.

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. Both environments constructed the provider adapter. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_agent_bytes.py](image_agent_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [thinking_agent.py](thinking_agent.py) | PASS (offline) | The request referenced the correct bundled file. |
