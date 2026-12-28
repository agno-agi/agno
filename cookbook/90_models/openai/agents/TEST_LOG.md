# OpenAI agent test log

## 2026-12-28 · Offline examples

**PASS** — All 18 scripts in this folder ran in the development and demo interpreters with intercepted network requests. The media checks used inert bytes. No live provider calls, media generation or external searches.

| Scripts | Observed offline |
| --- | --- |
| `structured_output.py`, `tool_use.py`, `citations.py` | Checked strict, guided and JSON modes, a simulated museum search, citations and a response without sources. |
| `db.py`, `memory.py`, `memory_events.py` | Restored SQLite history and displayed scripted memories and a session summary, including streamed updates. |
| `reasoning_with_constraints.py`, `verbosity_control.py` | Checked high reasoning effort and all three verbosity settings. |
| `image_agent.py`, `image_agent_bytes.py`, `image_agent_file.py`, `image_agent_with_memory.py`, `generate_images.py` | Checked URL, bytes and file inputs, a follow-up turn and saving a synthetic result. |
| `pdf_input_bytes.py`, `pdf_input_file_upload.py`, `pdf_input_local.py`, `pdf_input_url.py` | Checked the selected representation for each request with temporary files and placeholder IDs. |
| `knowledge.py` | Queried temporary PDFs with simulated embeddings and a local Chroma substitute for PgVector. The development check used the demo environment’s PDF fixture library. No PostgreSQL server was tested. |
