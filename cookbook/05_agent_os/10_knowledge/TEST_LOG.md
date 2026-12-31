# Test Log: 10_knowledge

## 28 December 2026 · Search an uploaded workshop note

**PASS** Both interpreters ran the server and search client with temporary Chroma and SQLite data and scripted embeddings. The client found the Cedar room and requested cleanup. Checked both loopback and in-process requests. No remote embedding service.

Tested on 2026-07-24 against Phase 3 base commit
`74c0bfb1499c2636aa7c3f1ccd8935ceeb824b4b`.

### basic.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the checked-in SQLite- and Chroma-backed server through
its main execution path, including the `skip_if_exists` seed insertion.

**Result:** The seed inserted one document, the app started on port 7777, and
`GET /health` returned `200` with status `ok`. `GET /config` discovered agent
`knowledge-assistant` and the single knowledge instance `AgentOS Knowledge`.
The live REST client below used that same server and knowledge instance.

---

### rest_api_knowledge.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the raw-httpx upload, status, list, search, delete, and
follow-up-read lifecycle against `basic.py`.

**Result:** `POST /knowledge/content` returned `202` for content
`2477354a-20a6-5364-a70e-b8ef4e494fb4`. Status polling observed `processing`
then `completed`. The paginated list contained two items: the server seed and
the upload. Search returned two results and matched the unique marker
`control-plane-3f063fd0`. DELETE returned `200`, and the follow-up content GET
returned `404`.

---

### basic.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/05_agent_os/10_knowledge/basic.py` as an app factory in both environments and on loopback with temporary SQLite and Chroma.

**Result:** Import did not create the stores. The knowledge and search endpoints shared one collection. OpenAI embedding transport was simulated. No model or embedding provider was contacted.

---

### rest_api_knowledge.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/05_agent_os/10_knowledge/rest_api_knowledge.py` twice against the local app and once through its HTTP entry point in each environment.

**Result:** The sample note finished processing, the returned passage named the Cedar room and the client removed the sample. A different server ID stopped the upload. Vector values were fixtures, so relevance was not measured.

---
