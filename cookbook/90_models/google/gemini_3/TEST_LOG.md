# Gemini 3 test log

## 2026-12-28 · Offline checks

Ran the [lesson commands](README.md) in the development and demo environments from isolated working directories with network access blocked. The real Agno components and Google response types used simulated SDK replies and placeholder output bytes. No live model, external search, file upload, media generation or playback was tested. Web tools and team delegation were configured but the simulated models did not call them.

| Script | Status | Observed offline |
| --- | --- | --- |
| `city_itinerary.py` | PASS | Consumed an async stream. |
| `annual_reports.py` | PASS | Built the search agent and handled a streamed answer. |
| `movie_review.py` | PASS | Validated a movie review and printed its fields. |
| `google_search.py` | PASS | Built the Google Search agent and handled a streamed answer. |
| `url_context.py` | PASS | The Gemini request included URL context. |
| `thinking_level.py` | PASS | Checked both low and high thinking levels. |
| `image_input.py` | PASS | Included a JPEG. A missing path stopped before any model request. |
| `image_generation.py` | PASS | The second request included the first result's bytes. Empty results and request failures stopped the edit. |
| `audio_input.py` | PASS | Sent the local MP3 bytes with the expected MIME type. |
| `text_to_speech.py` | PASS | Wrapped placeholder bytes in a WAV container. Empty results and request failures created no file. |
| `video_input.py` | PASS | Checked the local MP4 and the separate YouTube URI path. |
| `pdf_input.py` | PASS | The attachment retained its public PDF URL. |
| `csv_input.py` | PASS | The attachment contained the CSV data. |
| `file_search.py` | PASS | Requested cleanup of the new store after success, upload failure, indexing failure and query failure. |
| `prompt_caching.py` | PASS | Both requests reused the same cache. Cleanup ran on success and request failure. |
| `recipe_knowledge.py` | PASS | Indexed two recipe notes in Chroma with simulated embeddings. A local search returned results and the second prompt included history. |
| `tutor_memory.py` | PASS | Ran two sessions with separate message histories. Automatic recall was not tested. |
| `content_team.py` | PASS | Built three members and streamed the leader's reply. |
| `research_workflow.py` | PASS | Five agent requests ran through the full route. Short text stopped the gate. Both fact-check decisions passed. |
| `agent_os.py` | PASS | Imported the other lessons by module name. In-process GET /config returned the agents, team and workflow. Default startup made no embedding request. The recipe and tracing options enabled the ninth agent. No port was opened. |
| `_db.py` | PASS | Temporary SQLite databases closed and were removed at the end of the examples. |
