# Test log

## 25 December 2026 · Offline Chat Completions checks

Both development and demo interpreters imported all nine scripts without credentials, output or files. A network guard blocked external requests. Local fixtures intercepted the OpenAI client at `/v1/chat/completions` and simulated search. Every script also surfaced a rejected model request.

PostgreSQL and PgVector constructors ran without connecting. Session checks used SQLite. The PDF import and vector database operations were simulated. No live provider, search service, database server, media access or billing was tested.

Run the commands in the [README](README.md) from the repository root. Live calls can incur charges.

### basic.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/models/openai_completion/basic.py`.

**Result:** One nonstreaming request printed the full response. A simulated provider rejection raised before any story printed.

---

### basic_stream.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/models/openai_completion/basic_stream.py`.

**Result:** The stream printed both fragments once in order. An error event raised.

---

### cache_response.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/models/openai_completion/cache_response.py`.

**Result:** Two identical calls made one HTTP request per process. A second invocation used a fresh temporary directory. Both directories disappeared after use.

---

### tool_use.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/models/openai_completion/tool_use.py`.

**Result:** The news result reached the next model request with its original tool call ID. Both a direct answer and a failed follow-up were checked.

---

### image_agent.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/models/openai_completion/image_agent.py`.

**Result:** The first request contained the bridge URL as an image input. The simulated news result reached the next request. The script also handled a skipped search and a failed follow-up.

---

### reasoning_effort.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/models/openai_completion/reasoning_effort.py`.

**Result:** Both model requests carried the chosen effort for high, medium and low. The only search tool was web search. An invalid effort stopped before any request.

---

### structured_output.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/models/openai_completion/structured_output.py`.

**Result:** The three requests used strict JSON Schema, relaxed JSON Schema and JSON object mode. A complete pitch parsed in each mode. A missing rating failed local validation. An unknown mode stopped before any request.

---

### storage.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/models/openai_completion/storage.py`.

**Result:** The PostgreSQL adapter accepted the configured schema. Two SQLite runs each retained two turns in separate sessions. The follow-up contained the earlier Canada answer. Missing configuration and failed calls on either turn stopped the script.

---

### knowledge.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/models/openai_completion/knowledge.py`.

**Result:** The PgVector adapter used chat_demo.thai_recipes and the OpenAI embedder. The simulated PDF insert requested duplicate skipping. A retrieved passage reached the model. An empty index or missing configuration stopped before the model call.
