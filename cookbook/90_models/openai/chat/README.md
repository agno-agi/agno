# OpenAI Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `OPENAI_API_KEY`

```shell
export OPENAI_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs duckdb yfinance agno
```

### Retry examples

The [retry walkthrough](../../README.md#try-a-request-with-retries) uses OpenAI Responses. [Normal requests](with_retries.py) can incur charges. [The invalid model example](retry.py) intentionally triggers a provider error. A 400 or 404 response stops the request immediately.

### 4. Run basic Agent

```shell
python cookbook/90_models/openai/chat/basic.py
```

### 5. Run Agent with Tools

- DuckDuckGo Search

```shell
python cookbook/90_models/openai/chat/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/openai/chat/structured_output.py
```

### 7. Run Agent uses memory

```shell
python cookbook/90_models/openai/chat/memory.py
```

### 8. Run Agent that uses storage

```shell
python cookbook/90_models/openai/chat/db.py
```

### 9. Ask a question about a PDF

Set `PGVECTOR_DB_URL` to the SQLAlchemy URL for a development PostgreSQL database with pgvector. Use the `postgresql+psycopg://` driver. The script stores text and embeddings in a table named `ai.cookbook_pdf_<hash>`. Run it again with a different question to reuse the same index.

These examples send data to OpenAI and can incur charges. Use only files you can share. The PDF example sends extracted text for embedding, then sends the question and retrieved passages to OpenAI Responses.

```shell
uv pip install -U "psycopg[binary]" pgvector pypdf sqlalchemy
python cookbook/90_models/openai/chat/knowledge.py program.pdf "Where does the workshop take place?"
```

### 10. Retrieve an image from the last run

OpenAI Responses calls the image tool once. The script retrieves the image from the in-memory session, saves it in the system temporary directory and prints the path.

```shell
python cookbook/90_models/openai/chat/generate_images.py
```

### 11. Compare attachments

Set `OPENAI_API_KEY`. Model calls can incur charges. Pass only files you have
permission to share with OpenAI. Local examples send their contents in the
request. Use an existing PDF file ID in place of `file-REPLACE_ME`.

| Run from the repository root | What to look for |
| --- | --- |
| `python cookbook/90_models/openai/chat/image_agent.py` | Look for the name of the bridge and two visual clues. Change the URL to try another public landmark. |
| `python cookbook/90_models/openai/chat/image_agent_bytes.py photo.jpg` | Try a different JPEG and compare the descriptions. The filename stays local. |
| `python cookbook/90_models/openai/chat/image_agent_with_memory.py` | The second request refers to the original caption. Both turns share one in-memory session. |
| `python cookbook/90_models/openai/chat/pdf_input_bytes.py report.pdf` | Look for two points supported by the document. This sends the filename and PDF contents in the request. |
| `python cookbook/90_models/openai/chat/pdf_input_local.py report.pdf` | Compare the suggested starting point with the first page of the document. Agno sends the file contents inline. |
| `python cookbook/90_models/openai/chat/pdf_input_file_upload.py file-REPLACE_ME` | Pass the ID of an existing PDF available to your project. The script references that file without uploading it again or deleting it. |
| `python cookbook/90_models/openai/chat/pdf_input_url.py` | OpenAI retrieves the PDF from the URL. Change the ingredient and see which recipe the agent suggests. |
| `python cookbook/90_models/openai/chat/audio_input_local_file_upload.py recording.mp3` | Use a short recording of speech. The agent sends the MP3 to gpt-audio through Chat Completions and prints a written summary. |

For a comparison of automatic and explicit MIME types, run
`python cookbook/90_models/openai/chat/image_agent_file.py photo.jpg`.
That example sends the JPEG twice.

### 12. Ask about a recording

Use a short WAV recording of speech. These examples use `gpt-audio` through Chat Completions. The first streams a written summary. The second uses three turns of conversation and saves each spoken reply to a separate WAV file in the system temporary directory. It prints each path and leaves playback to you.

```shell
python cookbook/90_models/openai/chat/audio_input_agent.py recording.wav
python cookbook/90_models/openai/chat/audio_input_and_output_multi_turn.py recording.wav
```

### 13. Run Agent that generates audio

```shell
python cookbook/90_models/openai/chat/audio_output_agent.py
```

### 14. Run Agent that returns web search citations

```shell
python cookbook/90_models/openai/chat/citations.py
```

## Save a spoken announcement

Set `GOOGLE_API_KEY` and `OPENAI_API_KEY`. This example uses Gemini to call the OpenAI speech tool. Both services can incur charges. It writes an MP3 file in the system temporary directory and prints its path. Change the announcement and compare the two files.

```shell
uv pip install google-genai openai
python cookbook/90_models/openai/chat/text_to_speech_agent.py
```
