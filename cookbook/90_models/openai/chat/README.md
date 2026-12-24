# OpenAI examples

Start with [basic.py](basic.py). The text, image and PDF examples use OpenAI
Responses. The `gpt-audio` examples use Chat Completions. The custom role
map connects to Mistral through its OpenAI-compatible endpoint.

### 1. Create a virtual environment

```bash
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Set credentials

Set `OPENAI_API_KEY` in your shell for the OpenAI examples. Keep it private.
Model requests, searches and tool calls can incur charges. Each command
below runs independently from the repository root.

### 3. Install libraries

```bash
python -m pip install -U agno openai
```

### Retry examples

The [retry walkthrough](../../README.md#try-a-request-with-retries) uses OpenAI Responses. [Normal requests](with_retries.py) can incur charges. [The invalid model example](retry.py) intentionally triggers a provider error. A 400 or 404 response stops the request immediately.

### 4. Run a single prompt

Add `--stream` to see the reply arrive in pieces. Add `--async` to use the asynchronous API. Combine the flags to stream asynchronously. Each command makes one model request.

```bash
python cookbook/90_models/openai/chat/basic.py --stream
```

### 5. Search with a tool

The agent can send the query to a search service. Look for Friday visiting hours and a link to the Louvre. Change the question to try another museum.

```bash
python -m pip install -U ddgs
python cookbook/90_models/openai/chat/tool_use.py
```

### 6. Request a typed movie pitch

Look for the title, setting, character names and storyline. Compare the default strict schema with `--mode guided` and `--mode json`. Each run requests one pitch.

```bash
python cookbook/90_models/openai/chat/structured_output.py
```

### 7. Inspect memory and stored history

Install `sqlalchemy` for SQLite. Set `OPENAI_API_KEY` and run these examples
from the repository root. Provider requests can incur charges.

- [memory.py](memory.py) — Compare the rider’s long-term preferences with today’s trip details. Both stay in memory until exit. Summaries and memories can involve additional model calls.
- [access_memories_in_memory_completed_event.py](access_memories_in_memory_completed_event.py) — The agent streams its answer and prints the memories and summary as their events arrive. Both are held in memory until exit. These updates can incur extra model charges.
- [db.py](db.py) — The script closes its first SQLite connection, reopens the same temporary database and restores the meeting details. Look for two messages before the follow-up. The database is removed on exit.

```bash
python cookbook/90_models/openai/chat/db.py
```

### 8. Choose how to send a request

- [agent_flex_tier.py](agent_flex_tier.py) — Request Flex or add `--tier default` to try the default tier. Confirm your model and account support the selected tier.
- [verbosity_control.py](verbosity_control.py) — Add `--verbosity low` or `--verbosity medium` to change the amount of detail requested for the release note. Each run makes one request.
- [reasoning_o3_mini.py](reasoning_o3_mini.py) — Look for the single start time of `10:00`. This example needs access to `o3-mini`. Try changing Lee’s departure time and compare the answer.
- [custom_role_map.py](custom_role_map.py) — Set `MISTRAL_API_KEY` for this example. The Mistral endpoint receives the developer instruction as a system message. Look for Friday and the Oak room in the reply.

```bash
python cookbook/90_models/openai/chat/verbosity_control.py --verbosity low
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

### 13. Inspect spoken replies

Both scripts use `gpt-audio` through Chat Completions and can incur charges.
They print new WAV paths in the system temporary directory. The first script
saves a story and its sequel separately. The second prints the transcript
as it arrives, then shows the run metrics and saves the completed reply.

```shell
python cookbook/90_models/openai/chat/audio_output_agent.py
python cookbook/90_models/openai/chat/audio_output_stream.py
```

### 14. Inspect web search citations

Check the title and URL of each citation below the response. When no links are returned the example says so. Search requests can incur additional charges.

```shell
python cookbook/90_models/openai/chat/citations.py
```

## Save a spoken announcement

Set `GOOGLE_API_KEY` and `OPENAI_API_KEY`. This example uses Gemini to call the OpenAI speech tool. Both services can incur charges. It writes an MP3 file in the system temporary directory and prints its path. Change the announcement and compare the two files.

```shell
uv pip install google-genai openai
python cookbook/90_models/openai/chat/text_to_speech_agent.py
```
