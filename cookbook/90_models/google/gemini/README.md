# Google Gemini Cookbook

> Note: Fork and clone this repository if needed
>
> This cookbook is for testing Gemini models.

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export environment variables

If you want to use the Gemini API, you need to export the following environment variables:

```shell
export GOOGLE_API_KEY=***
```

If you want to use Vertex AI, you need to export the following environment variables:

```shell
export GOOGLE_GENAI_USE_VERTEXAI="true"
export GOOGLE_CLOUD_PROJECT="your-project-id"
export GOOGLE_CLOUD_LOCATION="your-location"
```

### 3. Install libraries

```shell
uv pip install -U google-genai ddgs yfinance agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/google/gemini/basic.py
```

### 5. Run Agent with Tools

- DuckDuckGo Agent

```shell
python cookbook/90_models/google/gemini/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/google/gemini/structured_output.py
```

### 7. Run Agent that uses storage

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/google/gemini/db.py
```

### 8. Run Agent that uses knowledge

Gemini handles both the chat and embedding requests. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb
python cookbook/90_models/google/gemini/knowledge.py
```

### 9. Transcribe an audio clip

The examples below send the supplied samples to Google and can incur charges. Compare [a local attachment](audio_input_local_file_upload.py), [an explicit upload](audio_input_file_upload.py) and the raw bytes below. The explicit upload examples use the Gemini Files API and request deletion of the uploaded file after use.

```shell
python cookbook/90_models/google/gemini/audio_input_bytes_content.py
```

### 10. Read a receipt

Compare the total from a local image with the result from an explicit upload.

```shell
python cookbook/90_models/google/gemini/image_input.py
```

or

```shell
python cookbook/90_models/google/gemini/image_input_file_upload.py
```

### 11. Find a key moment in a video

Compare the timestamp from the video bytes with the [local attachment](video_input_local_file_upload.py) or the [explicit upload](video_input_file_upload.py).

```shell
python cookbook/90_models/google/gemini/video_input_bytes_content.py
```

### Ask about a sample PDF

The [local input](pdf_input_local.py) sends a small PDF inline. The [upload example](pdf_input_file_upload.py) waits for the Gemini Files API to report that the PDF is active. It requests deletion of its own upload after the two questions. Compare the follow-up with the first answer.

```shell
python cookbook/90_models/google/gemini/pdf_input_local.py
```

### Search the sample files

Use a Gemini API key with access to File Search. Uploads, indexing and queries can incur charges. The scripts create remote stores, then ask Gemini to remove those stores and their contents on exit. Check your account if cleanup fails.

```shell
python cookbook/90_models/google/gemini/file_search_basic.py
python cookbook/90_models/google/gemini/file_search_advanced.py
python cookbook/90_models/google/gemini/file_search_image_upload.py
```

Start with the [manual](documents/technical_manual.md) and check the instructions for an amber light. The second script searches two stores. Its first question uses a metadata filter to select technical material. The second asks about both pairing and color options. The receipt example requires access to the multimodal embedding model `models/gemini-embedding-2`.

### 12. Run Agent with thinking budget configuration

```shell
python cookbook/90_models/google/gemini/agent_with_thinking_budget.py
```

### 13. Run agent with URL context

```shell
python cookbook/90_models/google/gemini/url_context.py
```

### 14. Run agent with URL context + Search Grounding

```shell
python cookbook/90_models/google/gemini/url_context_with_search.py
```

### 15. Run agent with Google Search

```shell
python cookbook/90_models/google/gemini/search.py
```

### 16. Run agent with Google Search Grounding

```shell
python cookbook/90_models/google/gemini/grounding.py
```

### 17. Run agent with Vertex AI Search

Configure Google credentials and the project and location above. Set `VERTEX_DATASTORE_ID` to the ID of an existing global data store. The [explicit credentials example](vertexai_with_credentials.py) also needs `GOOGLE_APPLICATION_CREDENTIALS` pointing to your local service account file.

```shell
python cookbook/90_models/google/gemini/vertex_ai_search.py
```

### 18. Run a basic agent on Gemini 3.8 Flash

```shell
python cookbook/90_models/google/gemini/gemini_3_8_flash.py
```

### 19. Run a market brief agent on Gemini 3.8 Flash

Combines Google Search grounding, URL context, and a structured output schema
to produce a source-backed competitive brief.

```shell
python cookbook/90_models/google/gemini/gemini_3_8_flash_market_brief.py
```

### 20. Run a basic agent on Gemini 4 Argon

```shell
python cookbook/90_models/google/gemini/gemini_4_argon.py
```

### 21. Run a technology evaluation agent on Gemini 4 Argon

Combines Google Search grounding, URL context, and structured output to compare
pgvector and Qdrant. Returns a recommendation with tradeoffs, risks, and sources.

```shell
python cookbook/90_models/google/gemini/gemini_4_argon_tech_evaluation.py
```

## Search with memory

Use Gemini with both chat history and a recipe index. This makes extra model and embedding calls. Both databases are temporary.

```shell
uv pip install lancedb sqlalchemy
python cookbook/90_models/google/gemini/storage_and_memory.py
```

## Share a session across models

Flash calculates the number of workshop seats. Pro reads the previous answer from SQLite and drafts an invitation.

```shell
uv pip install sqlalchemy
python cookbook/90_models/google/gemini/gemini_2_to_3.py
```

## Async chat history

Compare streamed and non-streamed responses in a single Gemini Pro session.

```shell
uv pip install sqlalchemy
python cookbook/90_models/google/gemini/gemini_3_pro.py
```

## Ask two questions about a cached file

Use a Gemini API key and a model with explicit caching. Leave `GOOGLE_GENAI_USE_VERTEXAI` unset. The script uploads the [Knowledge section of the examples index](../../../99_docs/INDEX.md#knowledge) as text, creates a five-minute cache and makes two requests. Caching and requests can incur charges. The script asks Google to delete the cache and file on exit. Check your account if cleanup fails.

```shell
python cookbook/90_models/google/gemini/file_upload_with_cache.py
```

Look for the script paths for custom chunking and retrieval, followed by the number of tokens read from the cache. Try a question about per-user isolation.

## Compare model settings and output types

Use `GOOGLE_API_KEY` with models that support the requested output. These requests can incur charges. The image and speech examples print a new file path in the system temporary directory. They leave the files there for inspection.

```shell
python cookbook/90_models/google/gemini/gemini_3_pro_thinking_level.py
python cookbook/90_models/google/gemini/image_generation.py
python cookbook/90_models/google/gemini/text_to_speech.py
```

Compare the workshop calculation at low and high thinking levels. For media, try changing the illustration style or greeting.

For Parallel web search, configure Google Cloud application default credentials, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` and either `PARALLEL_API_KEY` or a Marketplace subscription. Vertex AI and search charges can apply. Check the dates and source links in the reply.

```shell
python cookbook/90_models/google/gemini/parallel_grounding.py
```

## Use Gemini as an image tool

An OpenAI Responses agent calls a Gemini image agent once. Both services can incur charges. Install `openai` and `google-genai`, set `OPENAI_API_KEY` and choose a Google account with access to `gemini-3.1-flash-image`. The scripts keep their original filenames and use Gemini's native image output.

For the Gemini API, set `GOOGLE_API_KEY` and leave `GOOGLE_GENAI_USE_VERTEXAI` unset.

```shell
python cookbook/90_models/google/gemini/imagen_tool.py
```

For Vertex AI, configure Application Default Credentials and set `GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION` for your project.

```shell
python cookbook/90_models/google/gemini/imagen_tool_advanced.py
```

Open the printed path in the system temporary directory. Change the subject and rerun. The script keeps each result in a new file.
