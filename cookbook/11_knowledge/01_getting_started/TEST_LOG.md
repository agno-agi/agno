# Getting started checks

## 31 December 2026 · Offline checks

### website_per_page.py

**Status:** PASS

**Description:** Ran the reader with SQLite, a stand-in Qdrant module and simulated ingestion and response calls.

**Result:** The collection accepted the db argument. The script called ingestion once and requested one response.

---

## 28 December 2026 · Named lessons

### basic_rag.py, agentic_rag.py, gemini_knowledge.py

**Status:** PASS (offline)

**Description:** Use real in-memory retrieval with simulated embedding vectors and model responses. Exercise empty stores separately.

**Result:** The first prompt included the cold brew time. The agentic search returned both cup sizes. Both examples stopped before agent creation when the index was empty. The Gemini example retrieved the introduction through Chroma hybrid search. The PDF, Wikipedia and website sources were checked with provider substitutes only.

## 2026-12-25 · In-memory retrieval

Both Python 3.12 environments passed the focused import and pattern
checks. Ruff, formatting and mypy checks were run in development.
These runs used actual in-memory vector search and simulated model
responses and remote inputs. No live service was tested.

### gemini_knowledge.py

**Status:** PASS (offline)

**Command:** `.venv/bin/python cookbook/11_knowledge/01_getting_started/gemini_knowledge.py`

**Description:** Tested Gemini embeddings and a streamed tool call followed by a final answer.

**Result:** Chroma ran hybrid search and returned the introduction to the agent. The Google SDK methods used typed response fixtures.

---

## 2026-12-24 · Offline verification

**Status:** PASS (offline imports)

- `basic_rag.py`
- `agentic_rag.py`
- `loading_content.py`
- `website_per_page.py`

**Description:** Imported each file from a temporary working directory in both development and demo environments with no credentials and network calls blocked.

**Result:** All listed files imported silently without writing files or requiring optional provider packages missing from these environments. The Knowledge regression suite passed 148 tests with provider substitutes. Live services and model outputs remain unverified.

Ran 01 and 02 twice each against in-memory Qdrant with fixed embeddings. Both indexed the coffee guide. The intercepted agents used automatic context in 01 and a search tool in 02.

---

## 2026-12-24 · Live retrieval and answers

Used the demo environment, in-memory Qdrant, real OpenAI embeddings and the
Terra model. The local client warned that payload indexes have no effect in
memory. Both scripts read one document from the bundled coffee guide.

### basic_rag.py

**Status:** PASS

**Description:** Ran `.venvs/demo/bin/python cookbook/11_knowledge/01_getting_started/basic_rag.py` twice in disposable working directories.

**Result:** The cold brew response gave the guide's 12–24 hour range.

---

### agentic_rag.py

**Status:** PASS

**Description:** Ran `.venvs/demo/bin/python cookbook/11_knowledge/01_getting_started/agentic_rag.py` in a disposable working directory.

**Result:** The answer correctly identified the smaller cup as a 6 oz cappuccino and compared it with an 8–12 oz latte.

---

## 2026-12-24 · Offline setup checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. The suite replaces provider libraries with stand-ins.
It checks that importing the scripts below does no work. No external services
or paid model calls were used. Paths are relative to this folder.

Additional local runs used the actual retrieval adapters with network
access blocked, fixed embedding vectors and intercepted model responses.
The first two scripts ran with `.venvs/demo/bin/python` and the installed
Qdrant client. Its local payload index warning was expected.

### basic_rag.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** The in-memory Qdrant client ingested and returned the coffee guide on two runs. Confirmed automatic retrieval was enabled and the search tool was disabled.

---

### agentic_rag.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Two in-memory Qdrant runs returned the coffee guide. Confirmed the agent had a search tool and automatic retrieval was disabled.

---

### loading_content.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Verified four individual insert calls and one batch call. Real import skipped because the Wikipedia SDK is absent.

---

### website_per_page.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Verified the Qdrant URL, asynchronous insert and response calls. A separate network-blocked import passed in the demo environment. No site was crawled.

---
