# Google Gemini Cookbook

Run one script at a time from the repository root. Model requests, searches, uploads and storage can incur charges. Choose an account with access to the model and features used by the script. Only send data you can share with Google.

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export environment variables

For the Gemini API, set `GOOGLE_API_KEY` and leave `GOOGLE_GENAI_USE_VERTEXAI` unset. The Files API and File Search examples use this configuration.

```shell
export GOOGLE_API_KEY="your-api-key"
```

For Vertex AI, use a separate shell with Application Default Credentials. Set your project and a location supported by the requested model. The Gemini 3.7 Flash examples use the global endpoint.

```shell
export GOOGLE_GENAI_USE_VERTEXAI="true"
export GOOGLE_CLOUD_PROJECT="your-project-id"
export GOOGLE_CLOUD_LOCATION="global"
```

### 3. Install libraries

```shell
uv pip install -U google-genai ddgs yfinance agno
```

### 4. Ask for a two-sentence story

The script makes one request. Add `--stream` to watch it arrive, `--async` to use the asynchronous client, or both. The [web search tool example](tool_use.py) accepts the same options. To try a 30-second request timeout, run [timeout.py](timeout.py) with or without `--async`.

```shell
python cookbook/90_models/google/gemini/basic.py
```

### 5. Search the web

Check the dates and links in the two stories about the French space program. Change the topic to compare sources. The agent can send queries to external search services and make follow-up model requests.

```shell
python cookbook/90_models/google/gemini/tool_use.py
```

### 6. Validate an event plan

Review the date, duration, headcount and organizer in the [event plan](structured_output.py). Add `--stream` to follow Agno run events. This mode prints a progress message and reads the typed plan from the completion event. The provider returns one complete JSON response in both modes.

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

### Reuse a Gemini upload across two turns

The [reuse example](reuse_uploaded_file.py) streams an answer and asks for a one-sentence recap. Set `GOOGLE_API_KEY` and leave `GOOGLE_GENAI_USE_VERTEXAI` unset. Requests and uploads can incur charges. Use only files you can share.

Choose one command. Replace `files/your-id` with a Gemini Files API name you can access. With `--reuse`, a failed lookup stops the script and your file stays in your account. With `--path`, the script uploads an MP3, WAV, JPEG, PNG or PDF and requests deletion of that upload after both turns or on error.

```bash
python cookbook/90_models/google/gemini/reuse_uploaded_file.py --reuse files/your-id
python cookbook/90_models/google/gemini/reuse_uploaded_file.py --path cookbook/11_knowledge/assets/agno_description.mp3
```

Compare the recap with the streamed answer. The conversation stays in memory. Keep the original upload available for both turns. Check your account for leftover uploads if cleanup fails or you interrupt the script.

For an image of a public landmark, add `--search` and install `ddgs` to let the agent look for related news. Queries can reach external search services. Check the cited sources and dates.

### Compare local data with URL inputs

The [travel receipts](../../../99_docs/sdk/setup/data/receipts.csv) total £54. Change one amount and check the largest expense. The two PDF scripts pass a public HTTPS URL to Gemini. The second keeps the first reply in memory for a shopping list. Use a public video you can share to try another timestamp.

```shell
python cookbook/90_models/google/gemini/csv_input.py
python cookbook/90_models/google/gemini/external_url_input.py
python cookbook/90_models/google/gemini/pdf_input_url.py
python cookbook/90_models/google/gemini/video_input_youtube.py
```

For S3, configure AWS credentials with read access to one demo PDF. Set `AWS_DEFAULT_REGION` for the bucket, `S3_BUCKET` to its name and `S3_PDF_KEY` to the object key. The script sends Gemini a signed link valid for up to ten minutes. Anyone with the link can read the file during that time. Keep the link out of logs.

```shell
uv pip install boto3
python cookbook/90_models/google/gemini/s3_url_file_input.py
```

### Search the sample files

Use a Gemini API key with access to File Search. Uploads, indexing and queries can incur charges. The scripts create remote stores, then ask Gemini to remove those stores and their contents on exit. Check your account if cleanup fails.

```shell
python cookbook/90_models/google/gemini/file_search_basic.py
python cookbook/90_models/google/gemini/file_search_advanced.py
python cookbook/90_models/google/gemini/file_search_image_upload.py
```

Start with the [manual](documents/technical_manual.md) and check the instructions for an amber light. The second script searches two stores. Its first question uses a metadata filter to select technical material. The second asks about both pairing and color options. The receipt example requires access to the multimodal embedding model `models/gemini-embedding-2`.

### Trace one answer to two documents

The [async pipeline](file_search_rag_pipeline.py) uploads only the [manual](documents/technical_manual.md) and [brochure](documents/product_brochure.md). Check both files before running it. The script checks for indexing errors, asks one question and prints short source excerpts when Gemini returns them.

```shell
python cookbook/90_models/google/gemini/file_search_rag_pipeline.py
```

Check the finishes against the brochure. The manual explains why the light blinks amber and how long to hold the dial before pairing again. The script requests deletion of its new store even if the question fails. If interrupted, check the store name printed at startup.

The explicit upload uses the bundled MP4 by default. Pass `--path clip.mp4` for a different file or `--reuse files/your-id` for a video you already uploaded with the Gemini Files API. Use the exact file name from your account. The script waits for an active video, then asks for a timestamp. Add `--stream` to see the reply as it arrives.

```shell
python cookbook/90_models/google/gemini/video_input_file_upload.py
python cookbook/90_models/google/gemini/video_input_file_upload.py --reuse files/your-id --stream
```

The first command requests deletion of its own upload on exit. The second uses a separate, existing file and leaves it in your account. Check for leftover uploads after an interruption or a cleanup error.

### 12. Set a thinking budget

Run [thinking_agent.py](thinking_agent.py) to see the reported reasoning token count when available. Add `--stream` to watch the solution arrive. Check the two banks after every crossing.

This puzzle uses a token budget on Gemini 2.5 Pro. Try a larger budget and compare the crossings. For Gemini 3 Pro, see [thinking levels](gemini_3_pro_thinking_level.py).

```shell
python cookbook/90_models/google/gemini/agent_with_thinking_budget.py
```

### 13. Compare recipes with URL context

Check the reported cooking times and ingredients against both pages. Google fetches public URLs, and access to a page can change.

```shell
python cookbook/90_models/google/gemini/url_context.py
```

### 14. Combine URL context and Google Search

Check the overview against the page itself and the latest release against the cited source.

```shell
python cookbook/90_models/google/gemini/url_context_with_search.py
```

### 15. Search with Google's built-in tool

Check whether the answer links to recent developments. This example uses Gemini’s hosted search tool.

```shell
python cookbook/90_models/google/gemini/search.py
```

### 16. Ground a market summary in Google Search

Look for two dated developments and their sources. Change the market to compare results.

```shell
python cookbook/90_models/google/gemini/grounding.py
```

### 17. Use Vertex AI and a search data store

Configure Vertex AI as above. Start with the story, then try reading the sample Cloud Storage PDF with an identity that can access the object. For the policy question, set `VERTEX_DATASTORE_ID` to an existing global data store ID you can query. Adapt the question to the indexed documents. The final script reads `GOOGLE_APPLICATION_CREDENTIALS` as a service account JSON file. Keep credentials outside the checkout and use only a trusted file.

```shell
python cookbook/90_models/google/gemini/vertexai.py
python cookbook/90_models/google/gemini/gcs_file_input.py
python cookbook/90_models/google/gemini/vertex_ai_search.py
python cookbook/90_models/google/gemini/vertexai_with_credentials.py
```

### 18. Search the web with Gemini 3.8 Flash

Run one query using `WebSearchTools`. Add `--stream`, `--async` or both to change how the answer arrives. Tool use can send queries to third-party search providers and trigger additional model requests.

```shell
python cookbook/90_models/google/gemini/gemini_3_8_flash.py
```

### 19. Run a market brief agent on Gemini 3.8 Flash

Start with one brief about Agno. Check the dates behind the momentum rating and open the listed sources to verify the claims. The [market analyst](gemini_3_8_flash_market_brief.py) uses Google Search and URL context. Model requests and searches can incur charges.

Add `--watchlist` to request two briefs concurrently, one about Qdrant and one about LangSmith. Compare their sources, confidence ratings and caveats.

```shell
python cookbook/90_models/google/gemini/gemini_3_8_flash_market_brief.py
```

### 20. Search the web with Gemini 4 Argon

Run one query using `WebSearchTools`. Add `--stream`, `--async` or both to change how the answer arrives. Tool use can send queries to third-party search providers and trigger additional model requests.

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

Use Gemini with both chat history and a recipe index. This makes extra model and embedding calls. Both databases are temporary. Check that the recipe suggests jasmine rice while the diner prefers brown rice.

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

Use `GOOGLE_API_KEY` with models that support the requested output. These requests can incur charges. The illustration and editing examples use `gemini-3.1-flash-image`. Editing sends the [parallel workflow diagram](../../../04_workflows/assets/parallel_steps.png). The speech example uses `gemini-2.5-flash-preview-tts`. The image and speech examples print a new file path in the system temporary directory. They leave the files there for inspection.

```shell
python cookbook/90_models/google/gemini/gemini_3_pro_thinking_level.py
python cookbook/90_models/google/gemini/image_generation.py
python cookbook/90_models/google/gemini/image_editing.py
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
