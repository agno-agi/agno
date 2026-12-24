# Gemini 3 test log

## 2026-12-24 · Offline checks

Ran the [lesson commands](README.md) from an isolated working directory with network access blocked. The real Agno components and Google response types used simulated SDK replies and placeholder output bytes. No live model, external search, file upload, media generation or playback was tested. Web tools and team delegation were configured but the simulated models did not call them.

| Script | Status | Observed offline |
| --- | --- | --- |
| `1_basic.py` | PASS | Consumed an async stream. |
| `2_tools.py` | PASS | Built the search agent and handled a streamed answer. |
| `3_structured_output.py` | PASS | Validated a movie review and printed its fields. |
| `4_search.py` | PASS | Built the Google Search agent and handled a streamed answer. |
| `6_url_context.py` | PASS | The Gemini request included URL context. |
| `7_thinking.py` | PASS | Checked both low and high thinking levels. |
| `8_image_input.py` | PASS | Included a JPEG. A missing path stopped before any model request. |
| `9_image_generation.py` | PASS | The second request included the first result's bytes. Empty results and request failures stopped the edit. |
| `10_audio_input.py` | PASS | Sent the local MP3 bytes with the expected MIME type. |
| `11_text_to_speech.py` | PASS | Wrapped placeholder bytes in a WAV container. Empty results and request failures created no file. |
| `12_video_input.py` | PASS | Checked the local MP4 and the separate YouTube URI path. |
| `13_pdf_input.py` | PASS | The attachment retained its public PDF URL. |
| `14_csv_input.py` | PASS | The attachment contained the CSV data. |
| `15_file_search.py` | PASS | Requested cleanup of the new store after success, upload failure, indexing failure and query failure. |
| `16_prompt_caching.py` | PASS | Both requests reused the same cache. Cleanup ran on success and request failure. |
| `17_knowledge.py` | PASS | Indexed two recipe notes in Chroma with simulated embeddings. A local search returned results and the second prompt included history. |
| `18_memory.py` | PASS | Ran two sessions with separate message histories. Automatic recall was not tested. |
| `19_team.py` | PASS | Built three members and streamed the leader's reply. |
| `20_workflow.py` | PASS | Five agent requests ran through the full route. Short text stopped the gate. Both fact-check decisions passed. |
| `21_agent_os.py` | PASS | In-process GET /config returned the agents, team and workflow. Default startup made no embedding request. The recipe and tracing options enabled the ninth agent. No port was opened. |
| `_db.py` | PASS | Temporary SQLite databases closed and were removed at the end of the examples. |
